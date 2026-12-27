---
title: "Circuit breaker на Python: приклад з Redis і FastAPI"
description: "Що таке circuit breaker і як зробити його на Python: лічильник збоїв у Redis через INCR, пауза, відповідь 503 з Retry-After і обгортка навколо клієнта."
---

# Circuit breaker на Python: приклад з Redis і FastAPI

**Коротко.** Circuit breaker – це запобіжник: після кількох збоїв поспіль застосунок на деякий час перестає звертатися до сервісу й одразу відповідає `503` з `Retry-After`. Лічильник тримай у Redis і збільшуй командою `INCR`: пам'ять процесу не бачать інші воркери, а пара `GET` і `SET` губить збої.

> Крок 7 · розділ 5 з 7. Код: [`news_hub/llm.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/07_llm_api/news_hub/llm.py) (`CircuitBreaker`, `GuardedLLM`), [`news_hub/api.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/07_llm_api/news_hub/api.py) (`get_llm`, обробник `LLMError`).
> Приклади: [`examples/llm_api/breaker_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/llm_api/breaker_demo.py), [`examples/llm_api/api_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/llm_api/api_demo.py).
> Теорія: [Частина VI. Middleware, кеш, фонові задачі](../../06_middleware_cache_jobs/README.md); rate limit на `INCR` — [крок 4](../04_middleware_redis/rate_limit.md#two-commands).

!!! tip "Інтерактивна схема"
    [Аналіз новини LLM: провайдер, перевірка відповіді, circuit breaker](../../interactive/llm_analysis_flow.html){ target=_blank }

> **Що ти винесеш з цього розділу.** Ти зрозумієш, чому повтори й пул моделей не рятують, коли провайдер лежить хвилинами, і поставиш «запобіжник»: після серії збоїв застосунок кілька хвилин не турбує провайдера й одразу відповідає `503` з `Retry-After`. Ти побачиш, чому лічильник у пам'яті процесу не годиться, чому `GET` + `SET` губить збої на справжньому Redis, і як обгорнути будь-який клієнт breaker-ом, не змінюючи коду, що його викликає.

## Задача { #task }

Пул моделей і повтори з [розділу 2](gemini_pool.md) рятують від **короткого** збою: одна модель зайнята — інша відповідає. Але якщо Gemini лежить цілком, кожен запит на аналіз пройде весь пул: 4 моделі + повтор, кожна спроба — до 30 с тайм-ауту. Клієнти чекають, сервер тримає з'єднання, провайдер, що й так перевантажений, отримує ще більше запитів. Фонова задача на 20 новин пройде весь пул 20 разів.

**Circuit breaker** («автоматичний вимикач», «запобіжник») після серії збоїв перестає викликати провайдера на кілька хвилин і одразу відповідає `503`. Минула пауза — пробує знову.

## Ідея: автомат у щитку { #idea }

В електричному щитку стоїть автомат. Поки все гаразд, він **замкнений**: струм іде. Коли в мережі коротке замикання, автомат **вибиває**: струм не йде, і прилади не горять. Через якийсь час ти пробуєш увімкнути знову — якщо проблему усунуто, світло є.

| Щиток | Breaker у News Hub |
|---|---|
| автомат замкнений, струм іде | ключа `cb:llm:open` немає — провайдера викликаємо |
| кілька замикань поспіль — вибиває | 5 збоїв (`LLMUnavailable`) за 300 с → `SET cb:llm:open EX 300` |
| поки вибитий — прилади не отримують струму | `CircuitOpen` → `503` без виклику провайдера |
| табличка «спробуйте через 5 хвилин» | заголовок `Retry-After` |
| увімкнути знову | TTL минув, ключ зник сам — наступний запит іде до провайдера |

Сам автомат не знає, що за прилади в розетках. Так само breaker не знає, Gemini чи Claude за ним.

## Спершу — простий Python { #plain-python }

Перша думка — лічильник у пам'яті процесу. Ось такий «вимикач» — [`breaker_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/llm_api/breaker_demo.py):

```python title="examples/llm_api/breaker_demo.py (фрагмент)"
class MemoryBreaker:
    """Перша думка: лічильник у пам'яті процесу."""

    def __init__(self, threshold: int = 5, cooldown: float = 300) -> None:
        self.failures, self.threshold, self.cooldown, self.open_until = 0, threshold, cooldown, 0.0

    def allowed(self) -> bool:
        return time.monotonic() >= self.open_until

    def failure(self) -> None:
        self.failures += 1
        if self.failures >= self.threshold:
            self.open_until, self.failures = time.monotonic() + self.cooldown, 0
```

У продакшні застосунок працює кількома процесами (воркери uvicorn, а в кроці 11 — кілька контейнерів). Змоделюємо два процеси й шість збоїв, що випадково розподілились між ними:

??? question "Подумай: шість збоїв поспіль при порозі 5. Чи відкриється вимикач?"
    ```text
    $ python examples/llm_api/breaker_demo.py
    --- лічильник у пам'яті: два процеси застосунку ---
    6 збоїв, по 3 на процес → A відкритий: False | B відкритий: False
    ```

    Ні. Кожен процес бачив лише три збої зі своїх шести. Провайдер лежить, а обидва процеси продовжують його смикати. Ще гірше: після перезапуску лічильник обнуляється.

Висновок: стан вимикача має бути **спільним** для всіх процесів і переживати перезапуск. У News Hub для цього вже є Redis.

## Проблема: лічильник у Redis теж можна зламати { #incr }

Перенесемо лічильник у Redis. Стартовий код бота робив так: прочитати (`GET`), додати одиницю, записати (`SETEX`). Перевіримо на справжньому Redis 7: 20 корутин одночасно «реєструють збій» — одні через `GET` + `SET`, інші через `INCR`:

```python title="examples/llm_api/breaker_demo.py (фрагмент)"
    async def get_then_set() -> None:
        value = int(await redis.get("demo:getset") or 0)
        await redis.set("demo:getset", value + 1, ex=60)

    await asyncio.gather(*(get_then_set() for _ in range(20)))
    await asyncio.gather(*(redis.incr("demo:incr") for _ in range(20)))
```

??? question "Подумай: 20 збоїв. Скільки покаже кожен лічильник?"
    ```text
    $ REDIS_URL=redis://localhost:6379/5 python examples/llm_api/breaker_demo.py
    --- гонка лічильника --- справжній Redis
    20 одночасних збоїв → GET, потім SET: 3
    20 одночасних збоїв → INCR:           20
    ```

    Між `GET` і `SET` — мережа. 20 корутин прочитали майже одне й те саме число й записали те саме «+1». Поріг «5 збоїв» на такому лічильнику спрацював би приблизно на 30-му збої, а не на 5-му — саме тоді, коли провайдер лежить і запити сиплються разом.

    `INCR` — одна команда, яку Redis виконує атомарно: прочитати, додати й записати без перерви. Жоден збій не губиться. Той самий принцип, що в rate limit [кроку 4](../04_middleware_redis/rate_limit.md#two-commands).

На fakeredis різниці не видно — він не віддає керування між командами, тож гонка не виникає:

```text
$ python examples/llm_api/breaker_demo.py
--- гонка лічильника --- fakeredis
20 одночасних збоїв → GET, потім SET: 20
20 одночасних збоїв → INCR:           20
```

Через це тест `test_breaker_counts_concurrent_failures` перевіряє властивість (`"20"` і TTL у межах `window`), а не відтворює гонку.

## Зміна 1: стан у Redis { #breaker }

```python title="news_hub/llm.py — CircuitBreaker"
class CircuitBreaker:
    """N збоїв поспіль (за `window` секунд) → «відкрито» на `cooldown` секунд: провайдера не викликаємо.

    Закрито ─N збоїв→ Відкрито ─минув TTL→ Закрито (ключ зник сам). Успіх обнуляє лічильник.
    Лічильник — INCR (атомарно): при одночасних збоях жоден не губиться.
    """

    def __init__(self, redis: Redis, name: str = "llm", threshold: int = 5, window: int = 300,
                 cooldown: int = 300) -> None:
        self._redis = redis
        self.threshold, self.window, self.cooldown = threshold, window, cooldown
        self.failures_key, self.open_key = f"cb:{name}:failures", f"cb:{name}:open"

    async def retry_after(self) -> int:
        """0 — закрито (можна викликати); >0 — відкрито, стільки секунд лишилось."""
        try:
            ttl: int = await self._redis.ttl(self.open_key)
        except RedisError:
            logger.warning("breaker: Redis недоступний — вважаємо закритим")
            return 0                              # Redis упав — не вимикаємо через це LLM
        return max(ttl, 0)

    async def record_failure(self) -> None:
        try:
            async with self._redis.pipeline(transaction=True) as pipe:
                pipe.incr(self.failures_key)
                pipe.expire(self.failures_key, self.window, nx=True)     # вікно — від першого збою
                failures, _ = await pipe.execute()
            if failures >= self.threshold:
                await self._redis.set(self.open_key, 1, ex=self.cooldown)
                await self._redis.delete(self.failures_key)             # після паузи — рахуємо заново
                logger.error("breaker: відкрито після %s збоїв на %s с", failures, self.cooldown)
        except RedisError:
            logger.warning("breaker: Redis недоступний — збій не записано")

    async def record_success(self) -> None:
        try:
            await self._redis.delete(self.failures_key)
        except RedisError:
            pass
```

| Параметр / ключ | Значення | Що означає |
|---|---|---|
| `threshold` | `5` | стільки збоїв відкривають breaker |
| `window` | `300` с | TTL лічильника, від **першого** збою (`EXPIRE … NX`) |
| `cooldown` | `300` с | скільки breaker відкритий |
| `cb:llm:failures` | число | лічильник збоїв |
| `cb:llm:open` | `1` з TTL | «відкрито»; `TTL` ключа — це `Retry-After` |

Прочитаймо ключові рядки:

- **`pipeline(transaction=True)`** — `INCR` і `EXPIRE` ідуть однією транзакцією (`MULTI … EXEC`). Якщо процес упаде між ними, не лишиться лічильника без TTL, який жив би вічно.
- **`expire(..., nx=True)`** — TTL ставиться лише якщо його ще немає. Вікно рахується від **першого** збою, а не продовжується з кожним новим.
- **`retry_after()` — це просто `TTL cb:llm:open`.** Ключа немає — Redis повертає `-2`, `max(ttl, 0)` дає `0`: закрито.

Стану «напіввідкрито» (*half-open*) окремо немає: коли TTL `cb:llm:open` минув, ключ зникає сам, і наступний запит іде до провайдера. Збій — лічильник знову росте з нуля; успіх — `record_success` його видаляє.

| Було (стартовий код) | Стало | Навіщо |
|---|---|---|
| `failures = int(await redis.get(key) or 0) + 1`, потім `SETEX` | `INCR` + `EXPIRE … NX` в одній транзакції | одночасні збої не губляться |
| breaker усередині `ask()` | `GuardedLLM(inner, breaker)` — той самий інтерфейс | один breaker для будь-якого провайдера |
| відкритий breaker — рядок «AI сервіс тимчасово недоступний» | `CircuitOpen(retry_after)` → `503` + `Retry-After` | клієнт знає, коли повторити |

## Зміна 2: `GuardedLLM` — breaker як обгортка { #guarded }

Breaker міг би жити всередині `GeminiClient`. Але тоді для Claude довелося б писати його вдруге. Замість цього — обгортка з тим самим інтерфейсом:

```python title="news_hub/llm.py (фрагмент)"
class GuardedLLM:
    """Будь-який LLMClient + breaker: той самий інтерфейс, тож код, що викликає, не змінюється."""

    def __init__(self, inner: LLMClient, breaker: CircuitBreaker) -> None:
        self.inner, self.breaker = inner, breaker
        self.name = inner.name

    async def generate(self, prompt: str, *, system: str, schema: type[BaseModel]) -> LLMReply:
        if wait := await self.breaker.retry_after():
            raise CircuitOpen(wait)
        try:
            reply = await self.inner.generate(prompt, system=system, schema=schema)
        except LLMUnavailable:
            await self.breaker.record_failure()
            raise
        await self.breaker.record_success()
        return reply

    async def aclose(self) -> None:
        await self.inner.aclose()
```

`GuardedLLM` сам є `LLMClient`, тож `analyze_news` не знає, чи є breaker. Це патерн **декоратор**: той самий інтерфейс, додана поведінка. В API кожен клієнт загортається залежністю:

```python title="news_hub/api.py (фрагмент)"
def get_llm(client: Annotated[LLMClient, Depends(get_llm_client)], redis: RedisDep) -> LLMClient:
    """Будь-який клієнт — лише через breaker."""
    return GuardedLLM(client, CircuitBreaker(redis))


LLMDep = Annotated[LLMClient, Depends(get_llm)]
```

??? question "Подумай: breaker рахує лише `LLMUnavailable`. А `InvalidLLMOutput` — ні. Чому?"
    `LLMUnavailable` — провайдер **не відповів**. Серія таких збоїв означає, що сервіс лежить, і турбувати його далі марно.

    `InvalidLLMOutput` — провайдер **відповів**, хай і погано (двічі не за схемою, відмова, обрізана відповідь). Сервіс працює. Вимикати аналіз усім через одну дивну новину — неправильно.

    Зверни увагу: `400` від Gemini (невалідний ключ) — теж `LLMUnavailable`, тож неправильний ключ відкриє breaker після п'яти запитів. Це на краще: п'ятсот запитів з тим самим поганим ключем нічого б не дали. Тест `test_claude_failures_count_in_breaker` перевіряє, що збій Claude breaker рахує так само, як збій Gemini.

Покроково — поріг 5, провайдер не відповідає:

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph Q1 ["запити 1–4"]
        direction LR
        c1["TTL cb:llm:open<br>-2: ключа немає"] --> g1["провайдер:<br>LLMUnavailable"] --> f1["INCR failures<br>1 → 4"] --> r1["502"]
    end
    subgraph Q5 ["запит 5"]
        direction LR
        c5["ключа немає"] --> g5["провайдер:<br>LLMUnavailable"] --> f5["INCR → 5 = поріг<br>SET open EX 300"] --> r5["502"]
    end
    subgraph Q6 ["запит 6"]
        direction LR
        c6["TTL cb:llm:open<br>300"] --> r6["CircuitOpen<br>503, Retry-After: 300"]
    end
    subgraph Q7 ["через 300 с"]
        direction LR
        c7["ключ зник сам<br>TTL"] --> r7["знову виклик<br>провайдера"]
    end

    Q1 --> Q5 --> Q6 --> Q7

    class c1,c5,c7,f1 step
    class g1,g5,r1,r5 error
    class f5,c6,r6 warning
    class r7 success
```

## Результат { #result }

`GuardedLLM(FakeLLM([LLMUnavailable(…)] * 5), CircuitBreaker(redis))`, шість викликів поспіль; після кожного — стан ключів Redis (`breaker_demo.py`):

```text
--- GuardedLLM + CircuitBreaker: провайдер лежить ---
threshold/window/cooldown: 5 300 300 cb:llm:failures cb:llm:open
1 LLMUnavailable | failures = 1 | open TTL = -2
2 LLMUnavailable | failures = 2 | open TTL = -2
3 LLMUnavailable | failures = 3 | open TTL = -2
4 LLMUnavailable | failures = 4 | open TTL = -2
ERROR news_hub: breaker: відкрито після 5 збоїв на 300 с
5 LLMUnavailable | failures = None | open TTL = 300
6 CircuitOpen 300 | LLM тимчасово вимкнено після серії збоїв; спробуй через 300 с
provider calls: 5
```

`TTL = -2` — ключа немає. Після п'ятого збою лічильник видалено, `cb:llm:open` живе 300 с, шостий виклик до провайдера не дійшов (`provider calls: 5`).

??? question "Подумай: що побачить клієнт API на шостому запиті і чи зміниться щось у базі?"
    Той самий сценарій через API — [`api_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/llm_api/api_demo.py): справжній застосунок кроку (`TestClient`), `FakeLLM` через `dependency_overrides[get_llm_client]`. Колонки: номер запиту, статус, заголовок `Retry-After`, `detail`:

    ```text
    $ python examples/llm_api/api_demo.py
    --- провайдер лежить: шість запитів поспіль ---
    1 502 None провайдер LLM недоступний: моделі Gemini зараз недоступні
    2 502 None провайдер LLM недоступний: моделі Gemini зараз недоступні
    3 502 None провайдер LLM недоступний: моделі Gemini зараз недоступні
    4 502 None провайдер LLM недоступний: моделі Gemini зараз недоступні
    ERROR news_hub: breaker: відкрито після 5 збоїв на 300 с
    5 502 None провайдер LLM недоступний: моделі Gemini зараз недоступні
    6 503 300 LLM тимчасово вимкнено після серії збоїв; спробуй через 300 с
    provider calls: 5
    analyzed_at: None
    ```

    Шостий запит — `503` з `Retry-After: 300` і відповіддю за мілісекунди. Новина так і лишилась без аналізу (`analyzed_at: None`) — у базу нічого не записано.

## Два свідомі рішення { #decisions }

- **Redis упав — breaker пропускає виклики.** `retry_after()` повертає `0`, `record_failure` лише пише в журнал. Кеш і breaker — захист, а не умова роботи; без Redis аналіз працює, лише без захисту:

    ```text
    --- Redis недоступний ---
    WARNING news_hub: breaker: Redis недоступний — збій не записано
    WARNING news_hub: breaker: Redis недоступний — вважаємо закритим
    retry_after: 0
    ```

- **Стан — у Redis, а не в пам'яті процесу.** Кілька процесів чи контейнерів застосунку (крок 11 масштабує кількістю контейнерів) бачать той самий breaker, і перезапуск його не скидає.

??? question "Подумай: а чому б не зробити навпаки — Redis упав, значить вимикаємо аналіз, «щоб не ризикувати»?"
    Бо тоді збій **допоміжного** сервісу (Redis) вимикає **основну** функцію, хоча провайдер LLM може бути цілком здоровим. Захисний механізм не повинен ставати новою точкою відмови. Без Redis ми просто втрачаємо захист від серії збоїв — і пишемо про це в журнал.

Поглиблено: [Martin Fowler — CircuitBreaker](https://martinfowler.com/bliki/CircuitBreaker.html).

## Типові помилки { #mistakes }

| Помилка | Наслідок | Як правильно |
|---|---|---|
| лічильник у пам'яті процесу | кожен процес рахує свої збої, перезапуск скидає | Redis |
| `GET` + `SET` | одночасні збої губляться, поріг спрацьовує пізно | `INCR` + `EXPIRE … NX` в транзакції |
| рахувати `InvalidLLMOutput` як збій | одна дивна новина вимикає аналіз усім | лише `LLMUnavailable` |
| breaker усередині клієнта Gemini | для Claude — ще одна копія | обгортка `GuardedLLM` |
| `503` без `Retry-After` | клієнт повторює одразу й безперервно | `Retry-After` = TTL ключа |

## Правило { #rule }

!!! tip "Правило"
    Зовнішній сервіс, що може лежати хвилинами, — за circuit breaker: N збоїв → пауза → `503` з `Retry-After`. Лічильник — атомарний (`INCR` + `EXPIRE … NX` в одній транзакції), стан — спільний для всіх процесів (Redis). Breaker — обгортка з тим самим інтерфейсом, а не код усередині клієнта.

## Підсумок { #summary }

1. **Повтори рятують від секундного збою, breaker — від хвилинного.**
2. **Стан — у Redis:** спільний для процесів і переживає перезапуск.
3. **Лічильник — `INCR`:** на справжньому Redis `GET` + `SET` губить 17 збоїв з 20.
4. **`GuardedLLM` — декоратор:** той самий `LLMClient`, тож `analyze_news` не змінюється.
5. **Breaker рахує лише «не відповів»**, а Redis, що впав, не вимикає аналіз.

## Перевір себе { #check }

1. Чому стан breaker не можна тримати в атрибуті класу?
2. Навіщо `nx=True` в `expire`?
3. Звідки береться значення `Retry-After`?
4. Чому на fakeredis гонку `GET` + `SET` не видно?

??? success "Відповіді"

    1. Кожен процес застосунку має свою пам'ять: збої розподіляються між процесами й не сумуються; перезапуск обнуляє лічильник.
    2. Щоб вікно рахувалось від першого збою: без `nx` кожен новий збій продовжував би TTL, і лічильник міг би жити вічно при рідких збоях.
    3. Це `TTL` ключа `cb:llm:open` — скільки секунд лишилось до автоматичного «закриття».
    4. fakeredis виконує команди в тому самому процесі й не віддає керування між ними, тож корутини не перемежовуються між `GET` і `SET`.

**Далі:** [Як зменшити витрати на LLM API: база, кеш у Redis](db_cache_cost.md) — як зробити так, щоб модель бачила кожен текст лише один раз.

**Офіційна документація:** [Claude: Errors](https://platform.claude.com/docs/en/api/errors) — коди помилок і повтори.

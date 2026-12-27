---
title: "Gemini API на Python: async-клієнт і запасні моделі"
description: "Як викликати Gemini API асинхронно у FastAPI: client.aio, один клієнт на застосунок, перехід на запасну модель після 429 і 503, які помилки не повторювати."
---

# Gemini API на Python: async-клієнт і запасні моделі

**Коротко.** У FastAPI викликай Gemini через асинхронний `client.aio`, інакше один запит зупинить увесь сервер. Після помилок `404`, `429` чи `5xx` пробуй наступну модель зі списку. А `400`, `401` і `403` не повторюй: це помилка в запиті чи ключі, і друга спроба дасть те саме.

> Крок 7 · розділ 2 з 7. Код: [`news_hub/llm.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/07_llm_api/news_hub/llm.py) (`GeminiClient`, `AnthropicClient`), тести: [`tests/unit/test_llm.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/07_llm_api/tests/unit/test_llm.py).
> Приклади: [`examples/llm_api/blocking_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/llm_api/blocking_demo.py), [`examples/llm_api/pool_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/llm_api/pool_demo.py).
> Теорія: [Частина IV. Async](../../04_async/README.md), [LLM API: вибір моделі](../../09_integrations/llm_api.md#model-choice).

> **Що ти винесеш з цього розділу.** Ти побачиш на секундомірі, чому синхронний виклик моделі зупиняє весь сервер, і заміниш його асинхронним клієнтом `client.aio` — один на весь застосунок. Ти навчишся читати помилку провайдера за **кодом** і вирішувати: спробувати іншу модель, повторити цю саму чи здатися одразу. А ще побачиш, як той самий інтерфейс реалізує клієнт Claude.

## Задача { #task }

Виклик моделі триває секунди. Поки він іде, сервер має відповідати іншим запитам: Дмитро гортає стрічку, бот просить новини, фонова задача зберігає збір. А коли модель не відповідає (квота, перевантаження, тайм-аут), варто спробувати іншу — у кожної моделі Gemini **своя** квота.

Але не завжди. Якщо винен **наш** запит чи ключ, інша модель отримає те саме й відповість так само. Перебирати пул у такому разі — лише додавати затримку.

## Спершу — простий Python { #plain-python }

Стартовий код бота викликав синхронний SDK у потоці й щоразу створював новий клієнт:

```python title="ai_service.py (стартовий код, скорочено)"
text = await asyncio.to_thread(_call_gemini_sync, model, conversation, sys_prompt)

def _call_gemini_sync(model: str, prompt: str, system_prompt: str) -> str:
    client = genai.Client(api_key=config.GEMINI_API_KEY,
                          http_options=genai_types.HttpOptions(timeout=_HTTP_TIMEOUT_MS))
    response = client.models.generate_content(model=model, contents=prompt, config=...)
    return response.text
```

Чому тут потік? Тому що без нього синхронний виклик зупинив би **весь** цикл подій. Перевіримо на секундомірі: три одночасні «запити до моделі» по 0,5 с, модель імітує `sleep` — [`blocking_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/llm_api/blocking_demo.py):

```python title="examples/llm_api/blocking_demo.py (фрагмент)"
async def blocking_call() -> None:
    time.sleep(0.5)                 # синхронний SDK: цикл подій стоїть


async def async_call() -> None:
    await asyncio.sleep(0.5)        # client.aio: поки чекаємо, цикл обслуговує інших


async def thread_call() -> None:
    await asyncio.to_thread(time.sleep, 0.5)   # стартовий код: синхронний SDK у потоці
```

??? question "Подумай: скільки триватимуть три одночасні виклики в кожному з трьох варіантів?"
    ```text
    $ python examples/llm_api/blocking_demo.py
    time.sleep у корутині:  1.50 с
    asyncio.to_thread:      0.50 с
    await asyncio.sleep:    0.50 с
    ```

    Синхронний виклик у корутині виконує запити **по черзі**: 3 × 0,5 с. Увесь цей час сервер не відповідає нікому — навіть на `/health`. Потік рятує, але ціною окремого потоку ОС на кожен виклик. Асинхронний виклик дає той самий результат без потоків: поки чекаємо мережу, цикл подій обслуговує інших.

## Проблема { #problem }

У стартовому коді дві окремі болі:

1. **Потік там, де він не потрібен.** У `google-genai` є асинхронний клієнт (`client.aio`). Потік — це лише обхід, з власною ціною (пул потоків обмежений).
2. **Новий клієнт на кожен виклик.** Кожен `genai.Client(...)` — нове HTTP-з'єднання: TCP-рукостискання і TLS щоразу. А закрити клієнта ніхто не закриває.

І третя біль — про збої: стартовий код розпізнавав помилку за **словами** в тексті винятку. Текст провайдер може змінити будь-коли; код — ні.

## Ідея: черга до лікарів { #idea }

Уяви поліклініку з чотирма терапевтами. Ти записаний до першого, але:

- у нього **прийом закінчився** (квота, `429`) — йдеш до наступного, у нього свій графік;
- у нього **черга з коридору** (перевантаження, `503`) — йдеш до наступного; а якщо всі зайняті, можна ще раз заглянути до першого: черга могла розсмоктатися;
- **лікаря перевели** в іншу лікарню (модель прибрали, `404`) — до наступного;
- у тебе **немає паспорта** (невалідний ключ, `400`/`401`/`403`) — жоден лікар тебе не прийме. Обходити всіх чотирьох — марна трата часу.

| Поліклініка | `GeminiClient` |
|---|---|
| список лікарів по черзі | `MODEL_POOL` або `GEMINI_MODELS` |
| «прийом закінчився», «черга», «перевели» | `429`, `5xx`, `404` → наступна модель |
| «черга могла розсмоктатися» | `503` / `504` → один повтор першої перевантаженої моделі після паузи |
| «немає паспорта» | `400` / `401` / `403` → одразу `LLMUnavailable` |
| телефон реєстратури, а не новий запис щоразу | один клієнт `genai.Client` на застосунок |

## Зміна 1: `client.aio` і один клієнт на застосунок { #aio }

```python title="news_hub/llm.py (фрагмент)"
# Швидкі моделі першими: у кожної своя квота, тож коли одна вичерпала ліміт (429) чи перевантажена (503),
# наступна ще може відповісти. Моделі старіють: gemini-2.0-* уже повертають 404 (перевірено 10.12.2026).
# Аліаси «-latest» Google переводить на свіжу модель сам — пул старіє повільніше.
# Перевизначення без зміни коду: GEMINI_MODELS=модель1,модель2.
MODEL_POOL: list[str] = ["gemini-3.5-flash-lite", "gemini-flash-lite-latest", "gemini-3.5-flash", "gemini-2.5-flash"]
```

```python title="news_hub/llm.py — GeminiClient.__init__"
class GeminiClient:
    name = "gemini"

    def __init__(self, api_key: str, models: Iterable[str] = MODEL_POOL, timeout: float = LLM_TIMEOUT,
                 max_tokens: int = LLM_MAX_TOKENS) -> None:
        self.models = list(models)
        self.max_tokens = max_tokens
        self.timeout = timeout
        # Один клієнт на весь застосунок: він тримає пул HTTP-з'єднань
        # api_version явно: google-genai 3.0 змінив типову версію з v1beta на v1, а книгу (structured
        # output з response_json_schema, пул моделей) перевірено на v1beta
        self._client = genai.Client(api_key=api_key,
                                    http_options=genai_types.HttpOptions(api_version="v1beta",
                                                                         timeout=int(timeout * 1000)))
```

- **Клієнт створюється один раз** — у `make_llm()`, який викликає `lifespan`. Він тримає пул HTTP-з'єднань і перевикористовує їх.
- **Тайм-аут у `HttpOptions` — у мілісекундах:** `LLM_TIMEOUT=30` секунд → `30000`.
- **`api_version="v1beta"` явно:** нова версія SDK змінила типову версію API. Явне значення — захист від того, що оновлення бібліотеки тихо змінить поведінку.

Сам виклик:

```python title="news_hub/llm.py — GeminiClient.generate (головне)"
                response = await self._client.aio.models.generate_content(model=model, contents=prompt,
                                                                          config=config)
            ...
            usage = response.usage_metadata
            reply = LLMReply(
                text=response.text or "", model=model,
                input_tokens=(usage.prompt_token_count or 0) if usage else 0,
                # «думки» моделі (thinking) оплачуються як вихідні токени
                output_tokens=((usage.candidates_token_count or 0) + (usage.thoughts_token_count or 0))
                if usage else 0,
            )
```

- `await self._client.aio.models.generate_content(...)` не блокує цикл подій, тож `asyncio.to_thread` не потрібен.
- `response.text or ""`: заблокована чи обрізана відповідь має `text=None`. Порожній рядок потім не пройде `NewsAnalysis` — і це буде видно ([розділ 3](json_schema.md)), а не «тихо `None`».
- `output_tokens` = кандидати + «думки» (*thinking*): сучасні моделі «думають» перед відповіддю, і ці токени теж у рахунку.

Клієнт живе, поки живе застосунок: `lifespan` при зупинці викликає `await app.state.llm.aclose()`, як `redis.aclose()` у кроці 4:

```python title="news_hub/llm.py — GeminiClient.aclose"
    async def aclose(self) -> None:
        await self._client.aio.aclose()
```

??? question "Подумай: що станеться, якщо не закрити клієнта при зупинці?"
    Незакрита aiohttp-сесія SDK «переживе» цикл подій, і Python 3.10 друкує при виході `RuntimeError: Event loop is closed`. Через це ж контрактний тест ([розділ 7](endpoints_and_tests.md#contract)) закриває клієнта в `finally`. Тест `test_clients_close_http_sessions` перевіряє, що `aclose` обох клієнтів справді закриває їхні HTTP-сесії.

## Зміна 2: яка помилка — яка дія { #errors }

Помилку розпізнаємо за **кодом** (`APIError.code`), а не за словами в тексті винятку:

```python title="news_hub/llm.py (фрагмент)"
# Коди, після яких варто спробувати іншу модель: 404 — модель прибрали, 429 — квота, 5xx — перевантаження
RETRY_NEXT_MODEL = {404, 408, 429, 500, 502, 503, 504}
# 503/504 — модель перевантажена «саме зараз»: за мить вона часто вже відповідає. Тому перед тим як здатися,
# пробуємо першу перевантажену модель ще раз — один раз, після короткої паузи і лише якщо вкладаємось у тайм-аут.
RETRY_SAME_MODEL = {503, 504}
RETRY_BACKOFF = 1.0                                             # секунд паузи перед повтором
```

| Код | Що сталося | Дія |
|---|---|---|
| `404` | модель прибрали або перейменували | наступна модель пулу |
| `408` | тайм-аут на боці провайдера | наступна |
| `429` | квота моделі вичерпана | наступна: у кожної моделі своя квота |
| `500`, `502` | помилка провайдера | наступна |
| `503`, `504` | модель перевантажена «саме зараз» | наступна; якщо пул не допоміг — **один** повтор першої такої моделі після паузи |
| тайм-аут, обрив з'єднання | мережа | наступна |
| `400`, `401`, `403` | **наш** запит: невалідна схема, ключ, доступ | одразу `LLMUnavailable` — інша модель отримає той самий запит і той самий ключ |

Цикл, що втілює таблицю:

```python title="news_hub/llm.py — GeminiClient.generate (цикл спроб)"
        failures: list[str] = []
        attempts = list(self.models)          # черга спроб: повтор перевантаженої моделі додається в кінець
        retried = False
        began = time.monotonic()
        for index, model in enumerate(attempts):
            if index >= len(self.models):     # це повтор: пауза, але не довше за бюджет одного тайм-ауту
                if time.monotonic() - began + RETRY_BACKOFF > self.timeout:
                    break
                await asyncio.sleep(RETRY_BACKOFF)
            start = time.perf_counter()
            try:
                response = await self._client.aio.models.generate_content(model=model, contents=prompt,
                                                                          config=config)
            except genai_errors.APIError as error:
                failures.append(f"{model}: {error.code}")
                logger.warning("gemini %s → %s за %.1f с: %s", model, error.code, time.perf_counter() - start,
                               error.message)
                if error.code not in RETRY_NEXT_MODEL:
                    # подробиці провайдера — лише в лог; назовні — коротка причина
                    raise LLMUnavailable(f"gemini відхилив запит ({error.code})") from error
                if error.code in RETRY_SAME_MODEL and not retried:
                    attempts.append(model)
                    retried = True
                continue
            except NETWORK_ERRORS as error:                 # тайм-аут, обрив з'єднання
                failures.append(f"{model}: {type(error).__name__}")
                logger.warning("gemini %s → %s", model, type(error).__name__)
                continue
            ...                                              # успіх: LLMReply, рядок у журнал, return
        # Перелік моделей і кодів — для людини, що читає лог, а не для користувача бота
        logger.warning("gemini: жодна модель не відповіла: %s", ", ".join(failures))
        raise LLMUnavailable("моделі Gemini зараз недоступні")
```

Прочитаймо три рішення, захованих у циклі:

- **`attempts` — черга, яка може вирости.** Перша перевантажена модель (`503`/`504`) додається в кінець один раз (`retried`). Тому пул з 4 моделей дає не більше 5 спроб.
- **Повтор не виходить за тайм-аут.** Перед повтором перевіряємо, чи вкладаємось у `self.timeout` від початку виклику. Немає часу — здаємось одразу.
- **Подробиці — у журнал, назовні — коротко.** Текст помилки провайдера (`error.message`) і перелік моделей потрапляють лише в лог. Виняток, а з ним і відповідь API та повідомлення бота, каже коротко: «gemini відхилив запит (400)» або «моделі Gemini зараз недоступні». Користувачеві не треба знати назви моделей і внутрішні повідомлення Google.

Покроково — два запити з різними збоями:

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph A1 ["запит А, спроба 1: gemini-3.5-flash-lite"]
        direction LR
        a1["503 перевантаження"] --> a1r["є в RETRY_NEXT_MODEL<br>→ наступна"]
    end
    subgraph A2 ["запит А, спроба 2: gemini-flash-lite-latest"]
        direction LR
        a2["429 квота"] --> a2r["→ наступна"]
    end
    subgraph A3 ["запит А, спроба 3: gemini-3.5-flash"]
        direction LR
        a3["200 JSON"] --> a3r["LLMReply<br>model = gemini-3.5-flash"]
    end
    subgraph B1 ["запит Б, спроба 1: gemini-3.5-flash-lite"]
        direction LR
        b1["400 API key not valid"] --> b1r["наш запит хибний<br>LLMUnavailable, пул не перебираємо"]
    end

    A1 --> A2 --> A3
    A3 ~~~ B1

    class a1,a2 warning
    class a1r,a2r step
    class a3,a3r success
    class b1,b1r error
```

## Результат: сценарії без мережі { #result }

Справжній `GeminiClient`, але його `client.aio.models` підмінено об'єктом, що кидає задані помилки, — так само роблять тести в `test_llm.py`. Паузу перед повтором у демо вимкнено (`RETRY_BACKOFF = 0`) — [`pool_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/llm_api/pool_demo.py):

```text
$ python examples/llm_api/pool_demo.py
MODEL_POOL: ['gemini-3.5-flash-lite', 'gemini-flash-lite-latest', 'gemini-3.5-flash', 'gemini-2.5-flash']

===== 503, 429, ok =====
WARNING news_hub: gemini gemini-3.5-flash-lite → 503 за 0.0 с: provider says 503
WARNING news_hub: gemini gemini-flash-lite-latest → 429 за 0.0 с: provider says 429
INFO news_hub: gemini gemini-3.5-flash: 120+55 токенів за 0.0 с
reply: gemini-3.5-flash 120 55
tried: ['gemini-3.5-flash-lite', 'gemini-flash-lite-latest', 'gemini-3.5-flash']
```

`120+55`: підмінена відповідь має `prompt_token_count=120`, `candidates_token_count=40`, `thoughts_token_count=15`; «думки» додались до вихідних.

??? question "Подумай: перша модель відповіла `400`, а друга точно відповіла б `200`. Скільки моделей спробує клієнт?"
    Одну:

    ```text
    ===== 400 — наш запит хибний =====
    WARNING news_hub: gemini gemini-3.5-flash-lite → 400 за 0.0 с: provider says 400
    LLMUnavailable: gemini відхилив запит (400)
    tried: ['gemini-3.5-flash-lite']
    ```

    `400` — помилка запиту або ключа. Друга модель отримала б той самий запит з тим самим ключем. Те, що «друга точно відповіла б» у сценарії демо, — штучне; у житті вона відповіла б так само `400`.

Коли всі моделі вичерпали квоту:

```text
===== усі зайняті (429) =====
WARNING news_hub: gemini gemini-3.5-flash-lite → 429 за 0.0 с: provider says 429
WARNING news_hub: gemini gemini-flash-lite-latest → 429 за 0.0 с: provider says 429
WARNING news_hub: gemini gemini-3.5-flash → 429 за 0.0 с: provider says 429
WARNING news_hub: gemini gemini-2.5-flash → 429 за 0.0 с: provider says 429
WARNING news_hub: gemini: жодна модель не відповіла: gemini-3.5-flash-lite: 429, gemini-flash-lite-latest: 429, gemini-3.5-flash: 429, gemini-2.5-flash: 429
LLMUnavailable: моделі Gemini зараз недоступні
tried: ['gemini-3.5-flash-lite', 'gemini-flash-lite-latest', 'gemini-3.5-flash', 'gemini-2.5-flash']
```

Журнал знає все — яка модель і з яким кодом відмовила. Виняток каже коротко.

??? question "Подумай: чому на `429` немає повтору тієї самої моделі, а на `503` — є?"
    `429` означає «квота вичерпана». Через секунду вона не відновиться — квоти рахуються за хвилину й за добу. А `503` — «перевантажено саме зараз»: за мить модель часто вже відповідає. Запуск:

    ```text
    ===== перша перевантажена (503), решта 429, повтор першої =====
    WARNING news_hub: gemini gemini-3.5-flash-lite → 503 за 0.0 с: provider says 503
    WARNING news_hub: gemini gemini-flash-lite-latest → 429 за 0.0 с: provider says 429
    WARNING news_hub: gemini gemini-3.5-flash → 429 за 0.0 с: provider says 429
    WARNING news_hub: gemini gemini-2.5-flash → 429 за 0.0 с: provider says 429
    INFO news_hub: gemini gemini-3.5-flash-lite: 120+55 токенів за 0.0 с
    reply: gemini-3.5-flash-lite 120 55
    tried: ['gemini-3.5-flash-lite', 'gemini-flash-lite-latest', 'gemini-3.5-flash', 'gemini-2.5-flash', 'gemini-3.5-flash-lite']
    ```

    П'ята спроба — та сама перша модель, і цього разу вона відповіла. Повтор лише один: тест `test_gemini_retry_only_once` перевіряє, що навіть коли всі відповіді `503`, спроб рівно «пул + 1».

Тайм-аут мережі — теж привід іти далі:

```text
===== тайм-аут мережі, потім ok =====
WARNING news_hub: gemini gemini-3.5-flash-lite → TimeoutError
INFO news_hub: gemini gemini-flash-lite-latest: 120+55 токенів за 0.0 с
reply: gemini-flash-lite-latest 120 55
tried: ['gemini-3.5-flash-lite', 'gemini-flash-lite-latest']
```

А так виглядає справжній Gemini API з навмисно невалідним ключем (сервер кроку з `GEMINI_API_KEY=invalid-demo-key`):

```text
$ curl -X POST localhost:8000/api/news/7/analyze
{"detail":"провайдер LLM недоступний: gemini відхилив запит (400)"}
# журнал сервера
11:17:42 WARNING news_hub: gemini gemini-3.5-flash-lite → 400 за 0.2 с: API key not valid. Please pass a valid API key.
```

Gemini відповідає на невалідний ключ кодом **400** (`INVALID_ARGUMENT`), а не `401`. Тому рішення «переходити чи ні» ухвалюється за кодом, а таблицю кодів звіряють зі справжніми відповідями провайдера, а не з пам'яттю. Контрактний тест `test_gemini_accepts_request_shape` ([розділ 7](endpoints_and_tests.md#contract)) перевіряє саме цю відповідь.

## Мережеві збої: який саме виняток { #network }

SDK ходить у мережу через `aiohttp`, якщо він встановлений (у `news_hub` — так, скрапер з кроку 2), інакше через `httpx` (google-genai 1.x–2.x) або `httpx2` (google-genai 3.x: форк `httpx` з тими самими класами винятків). Тож «тайм-аут» — це різні винятки:

```python title="news_hub/llm.py (фрагмент)"
# Мережеві збої: SDK ходить через aiohttp, якщо він встановлений (у нас — так), інакше через httpx
# (google-genai < 3) або httpx2 (google-genai 3.x: форк httpx з тими самими класами винятків).
# Тайм-аут aiohttp — TimeoutError (у 3.10 — asyncio.TimeoutError, окремий клас).
try:
    import httpx2
    _HTTPX2_ERRORS: tuple[type[BaseException], ...] = (httpx2.TransportError,)
except ImportError:                                  # google-genai < 3 і без httpx2
    _HTTPX2_ERRORS = ()
NETWORK_ERRORS: tuple[type[BaseException], ...] = (TimeoutError, asyncio.TimeoutError, aiohttp.ClientError,
                                                    httpx.TransportError, *_HTTPX2_ERRORS)
```

Перевірка проти справжнього API з тайм-аутом в 1 мс (ключ невалідний — запит однаково не встигає дійти):

```text
>>> await GeminiClient("invalid-key", models=["gemini-2.5-flash", "gemini-flash-lite-latest"], timeout=0.001).generate(...)
WARNING news_hub: gemini gemini-2.5-flash → TimeoutError
WARNING news_hub: gemini gemini-flash-lite-latest → TimeoutError
WARNING news_hub: gemini: жодна модель не відповіла: gemini-2.5-flash: TimeoutError, gemini-flash-lite-latest: TimeoutError
LLMUnavailable: моделі Gemini зараз недоступні
```

??? question "Подумай: перша версія цього коду ловила лише `httpx.TransportError`. Тести з моком SDK були зелені. Що сталося б на справжньому тайм-ауті?"
    `TimeoutError` від aiohttp пролетів би повз `except` — аж до `500 Internal Server Error` у клієнта API. Мок SDK цього не показав би: мок кидає той виняток, який **ти** йому дав, а не той, який кидає справжня бібліотека. Знайшов це лише запуск проти справжнього API. Тепер тест `test_gemini_network_error_falls_back` перевіряє всі чотири варіанти: `TimeoutError`, `asyncio.TimeoutError`, `aiohttp.ServerDisconnectedError`, `httpx.ReadTimeout`.

Список моделей змінюється: моделі виводять з обігу (`gemini-2.0-*` уже відповідають `404`), тож `404` — теж «наступна модель». Тест `test_model_pool_is_current` стежить, щоб у пулі не лишилось застарілих моделей і був хоча б один аліас `-latest`. Пул можна задати без зміни коду: `GEMINI_MODELS=gemini-3.5-flash-lite,gemini-2.5-flash`. Актуальні назви — на сторінці [Gemini models](https://ai.google.dev/gemini-api/docs/models).

## Той самий інтерфейс — Claude { #anthropic }

`AnthropicClient` реалізує той самий протокол через офіційний SDK `anthropic`. Він обслуговує два значення `LLM_PROVIDER`: `claude` (модель за замовчуванням `claude-haiku-5-5`, `effort: low`) і `anthropic` (модель лише з `ANTHROPIC_MODEL`).

```python title="news_hub/llm.py — AnthropicClient (фрагмент)"
class AnthropicClient:
    """Claude через офіційний SDK `anthropic` (AsyncAnthropic). Без temperature/top_p/top_k і без prefill:
    Haiku 5.5 на них відповідає 400; глибину відповіді задає `output_config.effort`."""

    name = "anthropic"

    def __init__(self, api_key: str, model: str, timeout: float = LLM_TIMEOUT,
                 max_tokens: int = LLM_MAX_TOKENS, effort: Effort | None = None, name: str = "anthropic") -> None:
        self.model = model
        self.max_tokens = max_tokens
        self.effort = effort
        self.name = name
        # SDK сам повторює запит при 429/5xx і обриві з'єднання (max_retries) — власного циклу повторів немає;
        # timeout — на одну спробу, як у Gemini (LLM_TIMEOUT)
        self._client = anthropic.AsyncAnthropic(api_key=api_key, timeout=timeout, max_retries=2)

    async def generate(self, prompt: str, *, system: str, schema: type[BaseModel]) -> LLMReply:
        # structured outputs: відповідь — JSON за схемою (transform_schema пристосовує схему Pydantic);
        # перевірку Pydantic після відповіді це не скасовує — вона межа довіри
        output_config: OutputConfigParam = {"format": {"type": "json_schema",
                                                       "schema": anthropic.transform_schema(schema)}}
        if self.effort is not None:
            output_config["effort"] = self.effort
        try:
            response = await self._client.messages.create(
                model=self.model,
                max_tokens=self.max_tokens,
                system=system,
                messages=[{"role": "user", "content": prompt}],
                output_config=output_config,
            )
        # від конкретного до загального: кожен клас — свій висновок (і свій рядок у лозі)
        except (anthropic.AuthenticationError, anthropic.PermissionDeniedError) as error:
            raise self._unavailable(error, f"ключ не прийнято ({error.status_code})") from error
        except anthropic.RateLimitError as error:
            raise self._unavailable(error, "ліміт запитів (429)") from error
        except anthropic.InternalServerError as error:                 # 5xx, зокрема 529 «перевантажено»
            raise self._unavailable(error, f"сервіс перевантажений ({error.status_code})") from error
        except anthropic.APIStatusError as error:                      # 400, 404 (немає моделі) та інші
            raise self._unavailable(error, f"відхилив запит ({error.status_code})") from error
        except anthropic.APIConnectionError as error:                  # мережа, тайм-аут (APITimeoutError)
            raise self._unavailable(error, "немає з'єднання") from error
        # stop_reason — до читання тексту: відмова чи обрізаний JSON — не відповідь
        if response.stop_reason == "refusal":
            raise InvalidLLMOutput(f"{self.name}: модель відмовилась відповідати")
        if response.stop_reason == "max_tokens":
            raise InvalidLLMOutput(f"{self.name}: відповідь обрізано (max_tokens)")
        text = "".join(block.text for block in response.content if block.type == "text")
        return LLMReply(text=text, model=response.model, input_tokens=response.usage.input_tokens,
                        output_tokens=response.usage.output_tokens)
```

Тут ті самі ідеї, але засобами іншого SDK:

- **Повтори робить SDK** (`max_retries=2` на `429`, `5xx` і обрив), тож власного циклу немає.
- **Типізовані винятки замість кодів.** `anthropic` має окремий клас на кожну категорію помилки; `except` іде від конкретного до загального, і кожна гілка дає коротку причину назовні, а подробиці — у журнал (`_unavailable`).
- **`stop_reason` — до читання тексту.** Якщо модель відмовилась (`refusal`) або відповідь обрізано на `max_tokens`, текст не є повним JSON. Це `InvalidLLMOutput` (модель **відповіла**, лише не те), а не `LLMUnavailable`.

??? question "Подумай: чому відмова моделі — `InvalidLLMOutput`, а не `LLMUnavailable`? Хіба не однаково?"
    Ні, і це важливо для breaker ([розділ 5](circuit_breaker.md)). `LLMUnavailable` означає «провайдер не відповів» — і breaker рахує такі збої, щоб після серії перестати турбувати лежачий сервіс. Відмова ж — **відповідь**: сервіс працює. Вимикати аналіз через те, що модель відмовилась аналізувати один дивний заголовок, було б помилкою. Тест `test_claude_stop_reason_is_invalid_output` перевіряє обидва `stop_reason`.

| | Gemini | Claude |
|---|---|---|
| системна інструкція | `system_instruction=` у `GenerateContentConfig` | `system=` |
| вміст | `contents=prompt` | `messages=[{"role": "user", "content": prompt}]` |
| схема відповіді | `response_json_schema=schema.model_json_schema()` | `output_config={"format": {"type": "json_schema", …}}` |
| збій | пул моделей, рішення за кодом, один повтор перевантаженої | SDK сам повторює (`max_retries=2`), потім `LLMUnavailable` з короткою причиною |
| відмова, обрізана відповідь | порожній `text` → не пройде `NewsAnalysis` | `stop_reason` → `InvalidLLMOutput` одразу |
| токени | `usage_metadata.prompt_token_count`, `candidates_token_count + thoughts_token_count` | `usage.input_tokens`, `usage.output_tokens` |

Різниця між провайдерами — лише всередині класу. Решта `news_hub` цього не бачить. Перемикання — змінними: `LLM_PROVIDER=claude ANTHROPIC_API_KEY=…`.

## Типові помилки { #mistakes }

| Помилка | Симптом | Як правильно |
|---|---|---|
| синхронний SDK у `async def` | сервер «замерзає» на час виклику моделі | `client.aio` |
| новий клієнт на кожен виклик | нові TCP+TLS-з'єднання, незакриті сесії | один клієнт у `lifespan`, `aclose()` при зупинці |
| розпізнавати помилку за текстом | після зміни тексту провайдером логіка ламається | за кодом (`error.code`) або класом винятку |
| перебирати пул на `400`/`401` | ×4 затримка, той самий результат | одразу `LLMUnavailable` |
| ловити лише один клас мережевих помилок | тайм-аут → `500` | `NETWORK_ERRORS` з усіма класами |
| повідомлення провайдера в `detail` відповіді | користувач бачить внутрішні подробиці Google | подробиці — у журнал, назовні — коротка причина |

## Правило { #rule }

!!! tip "Правило"
    Асинхронний SDK — один клієнт на застосунок, створений у `lifespan` і закритий у ньому ж. Помилку провайдера розбирай за **кодом** (або класом винятку): «спробуй іншу модель» лише тоді, коли інша модель справді може відповісти (квота, перевантаження, мережа); помилка твого запиту чи ключа — одразу виняток. Подробиці — в журнал, назовні — коротко.

## Підсумок { #summary }

1. **Синхронний виклик у корутині зупиняє весь сервер**; `client.aio` — ні, і потоки не потрібні.
2. **Один клієнт на застосунок**, закритий у `lifespan`.
3. **Код помилки вирішує дію:** `404`/`408`/`429`/`5xx`/мережа → наступна модель; `503`/`504` → ще й один повтор після паузи в межах тайм-ауту; `400`/`401`/`403` → одразу виняток.
4. **Claude — той самий протокол:** повтори робить SDK, класи винятків замість кодів, `stop_reason` до тексту.

## Перевір себе { #check }

1. Чому `asyncio.to_thread` «працює», але гірший за `client.aio`?
2. Пул з 4 моделей, усі відповідають `503`. Скільки буде спроб і чому?
3. Чому в `detail` відповіді API немає тексту «API key not valid», хоча Google його надіслав?
4. Чому для `429` немає повтору тієї самої моделі?

??? success "Відповіді"

    1. Кожен виклик займає потік ОС із обмеженого пулу; асинхронний виклик лише чекає мережу в циклі подій, без потоків.
    2. П'ять: чотири моделі пулу і один повтор першої перевантаженої (`RETRY_SAME_MODEL`), якщо вкладаємось у тайм-аут.
    3. Подробиці провайдера йдуть лише в журнал; виняток (а з ним `detail`) містить коротку причину «gemini відхилив запит (400)».
    4. Квота не відновлюється за секунду; повтор лише витратив би час. `503` — тимчасове перевантаження, тому його повторюють.

**Далі:** [LLM structured output: відповідь у JSON через Pydantic](json_schema.md) — як змусити модель відповідати рівно чотирма полями і що робити, коли вона однаково відповідає не так.

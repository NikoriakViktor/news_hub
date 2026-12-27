---
title: "LLM клієнт на Python: один клас для Gemini і Claude"
description: "Як написати один інтерфейс для кількох мовних моделей на Python: Protocol, вибір провайдера змінною середовища, власні винятки і FakeLLM для тестів."
---

# LLM клієнт на Python: один клас для Gemini і Claude

**Коротко.** Опиши спільний інтерфейс через `Protocol` з одним методом `generate`, а для Gemini, Claude і тестів зроби окремі класи з цим методом. Провайдера обирай змінною середовища в одному місці. Збій повертай винятком, а не рядком, інакше текст помилки потрапить у базу як відповідь.

> Крок 7 · розділ 1 з 7. Код: [`news_hub/llm.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/07_llm_api/news_hub/llm.py).
> Приклади: [`examples/llm_api/plain_python_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/llm_api/plain_python_demo.py), [`examples/llm_api/client_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/llm_api/client_demo.py).
> Теорія: [LLM API](../../09_integrations/llm_api.md) у [Частині IX](../../09_integrations/README.md).

> **Що ти винесеш з цього розділу.** Ти побачиш, чому функція «спитай модель і поверни рядок» тихо псує базу, і заміниш її протоколом `LLMClient` з власною відповіддю `LLMReply` і власними винятками. Ти навчишся обирати провайдера змінною середовища в одному місці (`make_llm`) і отримаєш `FakeLLM` — модель, яка відповідає за сценарієм і дозволяє розробляти й тестувати без ключа й мережі.

## Задача { #task }

Аналіз новин має працювати з Gemini (безкоштовний ключ), з Claude (інший провайдер, та сама роль) і **без жодного провайдера** — у тестах і під час розробки. Ендпоінт, фонова задача й бот (крок 9) не повинні знати, хто саме відповідає.

Тарас віддав Дмитрові стартовий код свого Telegram-бота. Там уже є функція `ask(messages, system_prompt, redis_client)` лише для Gemini. Вона повертає рядок. І збій вона **теж** повертає рядком: «AI сервіс тимчасово недоступний…». Дмитро хоче просто викликати її з нового ендпоінта аналізу.

## Спершу — простий Python { #plain-python }

Сценарій Дмитра в мініатюрі, без FastAPI і без SDK — [`plain_python_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/llm_api/plain_python_demo.py):

```python title="examples/llm_api/plain_python_demo.py (фрагмент)"
def ask(title: str, provider_up: bool) -> str:
    """Стара функція: відповідь моделі — рядок; збій — ТЕЖ рядок."""
    if not provider_up:
        return "AI сервіс тимчасово недоступний, спробуйте пізніше"
    return json.dumps({"sentiment": "позитивна"}, ensure_ascii=False)

    ...
    database: dict[int, str] = {}
    for news_id, up in ((1, True), (2, False)):
        answer = ask("заголовок", provider_up=up)
        database[news_id] = answer                    # ніщо не заважає зберегти
```

??? question "Подумай: провайдер упав на другій новині. Що опиниться в «базі»?"
    Обидві «відповіді». Запуск:

    ```text
    --- ask(): збій виглядає як відповідь ---
    новина 1: збережено '{"sentiment": "позитивна"}'
    новина 2: збережено 'AI сервіс тимчасово недоступний, спробуйте пізніше'
    у «базі»: {1: '{"sentiment": "позитивна"}', 2: 'AI сервіс тимчасово недоступний, спробуйте пізніше'}
    ```

    Тип у обох — `str`. Ні mypy, ні `if`, ні сам Дмитро через місяць не відрізнять збій від відповіді. Новина 2 тепер «проаналізована» текстом про недоступний сервіс, і повторно її ніхто не аналізуватиме.

## Проблема { #problem }

У функції `ask` три болі, і всі виростають з того, що вона говорить «мовою Gemini» і повертає «просто рядок»:

1. **Збій неможливо відрізнити від відповіді.** Рядок про недоступний сервіс — того самого типу, що й JSON від моделі.
2. **Провайдер зашитий усередину.** Щоб перейти на Claude чи запустити тест без мережі, треба переписувати функцію або патчити SDK.
3. **Невідомо, скільки це коштувало і хто відповів.** Рядок не несе ні назви моделі, ні кількості токенів.

## Ідея: розетка і вилка { #idea }

У стіні — розетка стандартної форми. Чайник, ноутбук і пилосос дуже різні всередині, але в кожного вилка тієї самої форми. Розетці байдуже, що за прилад; приладу байдуже, звідки струм.

| Розетка | У News Hub |
|---|---|
| стандартна форма розетки | протокол `LLMClient`: метод `generate(prompt, *, system, schema) → LLMReply` |
| різні прилади з тією самою вилкою | `GeminiClient`, `AnthropicClient`, `FakeLLM`, `GuardedLLM` |
| перемикач «який прилад увімкнено» | `make_llm()` за змінною `LLM_PROVIDER` |
| запобіжник, що вибиває, а не «тихо гріє» | винятки `LLMUnavailable`, `InvalidLLMOutput`, `CircuitOpen` замість рядка |

## Як виглядає виклик LLM API { #anatomy }

Перш ніж будувати розетку, подивимось, що саме йде по дроту. Запит до моделі — звичайний HTTP POST з JSON; SDK лише загортає його в Python. Ось той самий запит, зібраний стандартною бібліотекою (але не надісланий) — [`examples/integrations/llm_plain_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/integrations/llm_plain_demo.py):

```text
$ python examples/integrations/llm_plain_demo.py
--- 1. запит — звичайний HTTP POST з JSON
   POST https://api.anthropic.com/v1/messages
   тіло: {'model': 'demo-model', 'max_tokens': 300, 'system': 'Аналізуй новину. Поверни JSON з полями summary і category.', 'messages': [{'role': 'user', 'content': '<news>НБУ знизив облікову ставку до 13%</news>'}]}
```

Частини запиту однакові в усіх провайдерів, різняться лише назви:

| Частина запиту | Що це | У `news_hub` |
|---|---|---|
| модель | назва: `gemini-3.5-flash-lite`, `claude-haiku-5-5` тощо; моделі з'являються й зникають | `MODEL_POOL`, `GEMINI_MODELS`, `CLAUDE_MODEL`, `ANTHROPIC_MODEL` |
| системна інструкція | роль і правила — окремо від даних | `SYSTEM_PROMPT` |
| вміст (`contents` / `messages`) | те, що аналізуємо | `build_prompt(title)` |
| формат відповіді | `application/json` + JSON Schema — модель відповідає саме такою структурою | `NewsAnalysis` |
| `max_output_tokens` / `max_tokens`, `temperature` | стеля відповіді; випадковість (0 — майже однаково щоразу) | `LLM_MAX_TOKENS=2048`; `temperature=0.2` у Gemini |

**Токен** — шматок тексту (частина слова). За вхідні й вихідні токени провайдер виставляє рахунок, і ліміти квоти теж рахуються в токенах і запитах за хвилину. Кирилиця ділиться на токени дрібніше за англійську: той самий зміст коштує більше.

**Ключ API** — секрет, що підтверджує, хто платить. Лише змінна середовища, ніколи в коді чи git.

## Зміна 1: протокол замість функції { #protocol }

Почнемо з того, що повертається. Замість рядка — власна відповідь і власні винятки:

```python title="news_hub/llm.py (фрагмент)"
class LLMError(Exception):
    """Базова помилка шару LLM."""


class LLMUnavailable(LLMError):
    """Провайдер не відповів (усі моделі пулу або помилка запиту) → API повертає 502."""


class InvalidLLMOutput(LLMError):
    """Відповідь моделі не годиться: двічі не пройшла схему, модель відмовилась чи обрізала відповідь → 502.

    Не рахується як збій провайдера в breaker: модель відповіла, лише не те.
    """


class CircuitOpen(LLMError):
    """Breaker відкритий: провайдера не викликаємо, поки не мине retry_after секунд → 503."""

    def __init__(self, retry_after: int) -> None:
        super().__init__(f"LLM тимчасово вимкнено після серії збоїв; спробуй через {retry_after} с")
        self.retry_after = retry_after


@dataclass(frozen=True)
class LLMReply:
    """Відповідь моделі + те, що потрібно для журналу й рахунку: яка модель, скільки токенів."""
    text: str
    model: str
    input_tokens: int = 0
    output_tokens: int = 0
```

Тепер «збій» і «відповідь» — різні **типи**. Збій не можна випадково зберегти: він летить як виняток, і код після `await llm.generate(...)` просто не виконується.

Далі — «форма розетки»:

```python title="news_hub/llm.py (фрагмент)"
class LLMClient(Protocol):
    """Будь-який провайдер: промпт + системна інструкція + схема відповіді → JSON-текст."""

    name: str

    async def generate(self, prompt: str, *, system: str, schema: type[BaseModel]) -> LLMReply: ...

    async def aclose(self) -> None:
        """Закрити HTTP-з'єднання клієнта (lifespan при зупинці застосунку)."""
```

**`Protocol`** (модуль `typing`) — опис «форми» об'єкта для mypy. Клас **не успадковує** `LLMClient`: достатньо мати `name`, `generate` і `aclose` з такими сигнатурами. Це «качина типізація», яку перевіряє mypy: `mypy --strict` звіряє форму там, де клієнт передається як `LLMClient`.

??? question "Подумай: чому `generate` приймає `system` і `schema` окремими параметрами, а не один готовий рядок промпту?"
    Бо провайдери передають їх **різними полями**: у Gemini системна інструкція — `system_instruction` у конфігурації, у Claude — поле `system`; схема — `response_json_schema` чи `output_config`. Якщо склеїти все в один рядок, кожному клієнтові довелося б розбирати його назад. А ще окремий канал для інструкції — частина захисту від промпт-ін'єкції ([розділ 4](prompt_injection.md)).

| Було (`ask()` у стартовому коді) | Стало (`llm.py`) | Навіщо |
|---|---|---|
| функція лише для Gemini | протокол `LLMClient`: `generate(prompt, *, system, schema) → LLMReply` | Gemini, Claude і фейк взаємозамінні; решта коду про провайдера не знає |
| відповідь — рядок | `LLMReply`: текст, модель, вхідні й вихідні токени | видно, хто відповів і скільки це коштувало |
| збій — теж рядок | винятки `LLMUnavailable`, `InvalidLLMOutput`, `CircuitOpen` | збій неможливо сплутати з відповіддю й зберегти як відповідь |
| breaker усередині `ask()` | `GuardedLLM` обгортає будь-який клієнт | breaker однаковий для всіх провайдерів ([розділ 5](circuit_breaker.md)) |

Реалізації протоколу:

```mermaid
flowchart LR
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    AN["analyze_news()<br>api.py, jobs.py"] --> P["LLMClient<br>generate(prompt, system, schema)"]
    P -.-> G["GeminiClient<br>пул моделей"]
    P -.-> A["AnthropicClient<br>claude або anthropic"]
    P -.-> F["FakeLLM<br>тести, LLM_PROVIDER=fake"]
    P -.-> GU["GuardedLLM<br>breaker + будь-який клієнт"]
    GU --> G

    class P decision
    class G,A success
    class F warning
    class GU,AN step
```

Ієрархія винятків теж частина контракту: усе, що летить із шару LLM, — підклас `LLMError`. API ловить його одним обробником і перетворює на `502` або `503` ([розділ 7](endpoints_and_tests.md#errors)).

## Зміна 2: `make_llm` — провайдер зі змінних середовища { #make-llm }

Перемикач «який прилад у розетці» — одна функція:

```python title="news_hub/llm.py (фрагмент)"
def make_llm(provider: str | None = None) -> LLMClient | None:
    """Клієнт за змінними середовища; None — ключа немає (API відповідатиме 503 «LLM не налаштовано»)."""
    provider = provider or os.getenv("LLM_PROVIDER", "gemini")
    if provider == "fake":
        return FakeLLM()
    if provider == "gemini":
        if not (key := os.getenv("GEMINI_API_KEY")):
            return None
        models = [m.strip() for m in os.getenv("GEMINI_MODELS", "").split(",") if m.strip()] or MODEL_POOL
        return GeminiClient(key, models)
    if provider == "claude":                 # Claude: модель за замовчуванням — проста й дешева
        if not (key := os.getenv("ANTHROPIC_API_KEY")):
            return None
        effort = os.getenv("CLAUDE_EFFORT", "").strip() or CLAUDE_EFFORT       # порожньо в .env — як не задано
        if effort not in EFFORTS:
            raise ValueError(f"CLAUDE_EFFORT: {effort!r} — одне з {', '.join(EFFORTS)}")
        return AnthropicClient(key, os.getenv("CLAUDE_MODEL", "").strip() or CLAUDE_MODEL,
                               effort=EFFORTS[EFFORTS.index(effort)], name="claude")
    if provider == "anthropic":              # крок 7: модель — лише з ANTHROPIC_MODEL
        key, model = os.getenv("ANTHROPIC_API_KEY"), os.getenv("ANTHROPIC_MODEL")
        return AnthropicClient(key, model) if key and model else None
    raise ValueError(f"невідомий LLM_PROVIDER: {provider!r} (gemini, claude, anthropic або fake)")
```

Прочитаймо гілки:

- `fake` — завжди `FakeLLM`, без ключа.
- `gemini` — без `GEMINI_API_KEY` повертає `None`; пул моделей можна перевизначити змінною `GEMINI_MODELS`.
- `claude` — без ключа `None`; модель і «зусилля» (`effort`) мають розумні значення за замовчуванням (`claude-haiku-5-5`, `low`), а хибне `CLAUDE_EFFORT` — помилка одразу.
- `anthropic` — старіший варіант: модель **лише** з `ANTHROPIC_MODEL`, без неї клієнта немає.
- будь-що інше — `ValueError`.

`make_llm()` викликається **один раз** у `lifespan`, а клієнт живе в `app.state.llm`, як Redis з кроку 4:

```python title="news_hub/api.py — lifespan (фрагмент)"
@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    setup_logging()
    app.state.redis = make_redis()       # таблиці створює міграція: alembic upgrade head
    app.state.llm = make_llm()           # None — немає ключа: аналіз відповідатиме 503
    yield
    if app.state.llm is not None:
        await app.state.llm.aclose()     # HTTP-сесія клієнта LLM
    await app.state.redis.aclose()       # після зупинки — закрити з'єднання з Redis
    await engine.dispose()               # і пул з'єднань з базою
```

Чому не lifespan-залежність, як сховище в кроці 1? Клієнт LLM передається у **фонову задачу** пакетного аналізу, яка працює вже після відповіді й поза `Depends`. Тому він мусить жити весь час роботи застосунку і лежить в `app.state`; ендпоінти дістають його залежністю `get_llm_client` ([розділ 7](endpoints_and_tests.md#deps)). Правило вибору — у [кроці 1](../01_fastapi_basics/depends_and_lifespan.md#lifespan-function).

## Результат { #result }

Що повертає `make_llm` за різних змінних — [`client_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/llm_api/client_demo.py) (ключі несправжні: клієнти при створенні лише зберігають ключ і нікуди не ходять):

```text
$ python examples/llm_api/client_demo.py
--- make_llm ---
без змінних: None
LLM_PROVIDER=fake: FakeLLM name='fake' 
gemini + ключ: GeminiClient name='gemini' ['gemini-3.5-flash-lite', 'gemini-flash-lite-latest', 'gemini-3.5-flash', 'gemini-2.5-flash']
claude + ключ: AnthropicClient name='claude' claude-haiku-5-5
anthropic без ANTHROPIC_MODEL: None
ValueError: невідомий LLM_PROVIDER: 'openai' (gemini, claude, anthropic або fake)
```

??? question "Подумай: «немає ключа» — це `None`, а «невідомий провайдер» — виняток. Чому така різниця?"
    Бо наслідки різні.

    **Немає ключа — застосунок стартує.** Стрічка, пошук і збір працюють, а аналіз відповідає `503` з підказкою, яку змінну задати. Це нормальний стан для розробника фронтенду, якому аналіз не потрібен.

    **Невідомий провайдер — застосунок не стартує.** Помилка в назві (`LLM_PROVIDER=gemeni`) — це одруківка, і краще дізнатися про неї при запуску, а не з першим запитом на аналіз через тиждень.

Так виглядає «немає ключа» з боку клієнта (сервер кроку запущено без `GEMINI_API_KEY` і без `LLM_PROVIDER`):

```text
$ curl -i -X POST localhost:8000/api/news/50/analyze
HTTP/1.1 503 Service Unavailable
x-ratelimit-limit: 10
x-ratelimit-remaining: 9

{"detail":"LLM не налаштовано: задай GEMINI_API_KEY (або LLM_PROVIDER=claude + ANTHROPIC_API_KEY)"}
$ curl localhost:8000/health
{"status":"ok"}
```

А так — одруківка в назві провайдера (`LLM_PROVIDER=gemeni fastapi dev`, рядки з журналу запуску):

```text
INFO:     Waiting for application startup.
ValueError: невідомий LLM_PROVIDER: 'gemeni' (gemini, claude, anthropic або fake)
ERROR:    Application startup failed. Exiting.
```

## `FakeLLM`: провайдер без мережі { #fake-llm }

`FakeLLM` реалізує той самий протокол. Він відповідає **за сценарієм** — рядки й винятки по черзі — і запам'ятовує всі промпти:

```python title="news_hub/llm.py (фрагмент)"
class FakeLLM:
    """Відповідає за сценарієм: FakeLLM(['{…}', LLMUnavailable('…')]) — по черзі; черга порожня → demo_reply.

    `calls` — усі промпти, які отримав клієнт: тест перевіряє, що саме пішло б у модель і скільки разів.
    """

    name = "fake"

    def __init__(self, replies: Iterable[str | Exception] = (),
                 fallback: Callable[[str], str] = demo_reply) -> None:
        self.replies: deque[str | Exception] = deque(replies)
        self.fallback = fallback
        self.calls: list[str] = []
        self.systems: list[str] = []

    async def generate(self, prompt: str, *, system: str, schema: type[BaseModel]) -> LLMReply:
        self.calls.append(prompt)
        self.systems.append(system)
        reply = self.replies.popleft() if self.replies else self.fallback(prompt)
        if isinstance(reply, Exception):
            raise reply
        return LLMReply(text=reply, model="fake", input_tokens=len(prompt) // 4, output_tokens=len(reply) // 4)
```

??? question "Подумай: сценарій `FakeLLM([OK, LLMUnavailable("503")])`, три виклики поспіль. Що поверне кожен?"
    Перший — `OK`, другий — виняток, третій (черга порожня) — `demo_reply`. Запуск `client_demo.py`:

    ```text
    --- FakeLLM: відповідь, збій, далі без сценарію ---
    1 LLMReply(text='{"summary": "НБУ знизив облікову ставку.", "category": "Економіка", "sentiment": "позитивна", "keywords": ["НБУ", "облікова ставка"]}', model='fake', input_tokens=18, output_tokens=33)
    2 LLMUnavailable: 503
    3 LLMReply(text='{"summary": "Нацбанк знизив облікову ставку до 13%", "category": "Інше", "sentiment": "нейтральна", "keywords": ["нацбанк", "знизив", "облікову", "ставку"]}', model='fake', input_tokens=18, output_tokens=39)
    calls: 3
    systems однакові: True
    ```

- Токени фейк рахує як `len(text) // 4` — грубо, але досить, щоб тест перевірив, що токени **обох** спроб додаються ([розділ 3](json_schema.md#retry)).
- Коли сценарій закінчився, відповідає `demo_reply`: «Інше / нейтральна», ключові слова — довгі слова заголовка. Тест `test_demo_reply_is_valid_for_every_snapshot_title` перевіряє, що така відповідь проходить `NewsAnalysis` для кожного з 168 заголовків знімка. Тому `LLM_PROVIDER=fake` годиться для розробки фронтенду й бота без ключа.
- `calls` і `systems` — «чорна скринька»: тест бачить, що саме пішло б у модель і скільки разів.

## Коли LLM, а коли звичайний код { #when-llm }

LLM — не заміна всім правилам. У `news_hub` мова й джерело лишаються правилами (`NewsItem` виводить їх з URL): там модель лише додала б витрат і помилок.

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    Q1{"відповідь можна<br>обчислити правилом?"}
    Q2{"помилка у відповіді<br>дорога?"}
    Q3{"відповідь можна<br>перевірити схемою?"}
    R1["звичайний код<br>мова з URL, домен, дата"]
    R2["LLM + схема + Pydantic<br>тема, тональність, підсумок"]
    R3["LLM лише як підказка<br>людина вирішує"]
    R4["LLM з обмеженим виходом<br>переліки, довжина, повтор"]

    Q1 -- так --> R1
    Q1 -- ні --> Q2
    Q2 -- так --> R3
    Q2 -- ні --> Q3
    Q3 -- так --> R2
    Q3 -- ні --> R4

    class Q1,Q2,Q3 decision
    class R1,R2 success
    class R3 warning
    class R4 step
```

??? question "Подумай: чи варто доручити моделі визначати мову новини?"
    Ні. Мова записана в URL (`/rus/`, `/ukr/`) — це правило, яке дає правильну відповідь у 100% випадків, миттєво й безкоштовно. Модель тут могла б лише помилитися й коштувати грошей. LLM — для того, що правилом не обчислюється: тема, тональність, підсумок.

## Типові помилки { #mistakes }

| Помилка | Що станеться | Як правильно |
|---|---|---|
| повертати збій рядком | рядок про збій збережеться як аналіз | виняток (`LLMUnavailable`) |
| створювати клієнта SDK у кожному ендпоінті | нове з'єднання на кожен запит, ніхто його не закриває | один клієнт у `lifespan`, `aclose()` при зупинці |
| ключ у коді чи в `.env` у git | ключ потрапить у репозиторій і в чужі руки | лише змінна середовища |
| мовчки замінити невідомий `LLM_PROVIDER` на фейк | «аналіз» у продакшні від `FakeLLM` | `ValueError` при старті |

## Правило { #rule }

!!! tip "Правило"
    Зовнішню модель ховай за власним інтерфейсом: один метод, власна відповідь (`LLMReply`), власні винятки. Провайдер обирається змінною середовища в одному місці (`make_llm` у `lifespan`). Збій — завжди виняток, ніколи не рядок, схожий на відповідь.

## Підсумок { #summary }

1. **Рядок для збою — пастка:** він того самого типу, що й відповідь, і тихо потрапляє в базу.
2. **`LLMClient` — форма розетки:** `generate(prompt, *, system, schema) → LLMReply` і `aclose()`; Gemini, Claude, фейк і breaker мають ту саму форму.
3. **`make_llm` — один перемикач:** `None` без ключа (застосунок працює, аналіз — `503`), `ValueError` на одруківку (застосунок не стартує).
4. **`FakeLLM` відповідає за сценарієм** і записує промпти — основа тестів без мережі.

## Перевір себе { #check }

1. Чим `LLMReply` кращий за рядок, навіть коли провайдер відповів успішно?
2. Чому клас `GeminiClient` не успадковує `LLMClient`, а mypy однаково приймає його там, де очікується `LLMClient`?
3. `LLM_PROVIDER=anthropic`, ключ є, а `ANTHROPIC_MODEL` не задано. Що поверне `make_llm()` і що побачить клієнт API?
4. Чому клієнт LLM лежить в `app.state`, а не в lifespan-залежності?

??? success "Відповіді"

    1. Він несе назву моделі й кількість токенів — видно, хто відповів і скільки це коштувало. А збій тепер узагалі не `LLMReply`, а виняток.
    2. `LLMClient` — `Protocol`: mypy перевіряє форму (атрибут `name`, методи `generate` і `aclose` з тими самими сигнатурами), а не успадкування.
    3. `None`. Застосунок стартує, а `POST /api/news/{news_id}/analyze` відповідає `503` «LLM не налаштовано».
    4. Клієнт потрібен фоновій задачі пакетного аналізу, яка працює поза `Depends` і після відповіді. Тому він живе весь час роботи застосунку — у `lifespan` + `app.state`; ендпоінти отримують його залежністю `get_llm_client`.

**Далі:** [Gemini API на Python: async-клієнт і запасні моделі](gemini_pool.md) — як `GeminiClient` говорить з Google, не блокуючи сервер, і що робити, коли модель зайнята.

**Офіційна документація:** [Claude: Messages API](https://platform.claude.com/docs/en/build-with-claude/working-with-messages) — запит і відповідь; [Gemini API](https://aistudio.google.com/docs/text-generation) — генерація тексту.

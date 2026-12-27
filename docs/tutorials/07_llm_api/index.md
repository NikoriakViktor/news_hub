---
title: "Аналіз новин через LLM на Python: проєкт із FastAPI"
description: "Як додати в застосунок на FastAPI аналіз тексту мовною моделлю: свій клієнт, відповідь у JSON, захист від збоїв, кеш і тести без витрат. Крок 7 агрегатора."
---

# Аналіз новин через LLM на Python: проєкт із FastAPI

**Коротко.** Мовна модель відповідає довго, коштує грошей і може помилитися, тому поводься з нею як із ненадійним сервісом. Сховай виклик за власним класом, проси відповідь за JSON-схемою, перевіряй її через Pydantic, зберігай результат у базі й кеші, а після серії збоїв роби паузу.

> **Код кроку:** [`steps/07_llm_api`](https://github.com/NikoriakViktor/news_hub/tree/main/steps/07_llm_api).
>
> **Передумови:** [Крок 6. AI-інструменти розробника](../06_ai_dev_tools/index.md): є друге джерело (RSS «Української правди»), `CLAUDE.md` з правилами проєкту, 113 тестів.
>
> **Приклади до кроку:** [`examples/llm_api/`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/llm_api) — виводи на сторінках кроку отримано цими скриптами або запуском сервера кроку. Жоден скрипт не ходить до справжньої моделі й не потребує ключа.

!!! tip "Інтерактивна схема"
    [Аналіз новини LLM: провайдер, перевірка відповіді, circuit breaker](../../interactive/llm_analysis_flow.html){ target=_blank }

> **Що ти винесеш з цього кроку.** Ти навчишся вбудовувати в API залежність, яка поводиться зовсім не як функція: відповідає секундами, коштує грошей, іноді мовчить, говорить вільним текстом і слухається інструкцій з чужого тексту. Ти сховаєш її за власним інтерфейсом, змусиш відповідати JSON за схемою, перевіриш відповідь Pydantic, поставиш запобіжник від серії збоїв і кеш від повторних витрат, а ще напишеш тести, які не витрачають ані копійки.

## Де ми зараз { #where }

Після кроку 6 агрегатор збирає новини з rbc.ua і RSS, перевіряє їх моделлю `NewsItem`, зберігає в базі (крок 3), кешує стрічку в Redis, обмежує дорогі запити rate limit-ом і збирає у фоні (крок 4). Тести покривають усе це без мережі (крок 5).

Фільтр уже прибирає дублі й биті записи, але читати все одно доводиться все. Пізній вечір, Дмитро не може заснути й відкриває статистику агрегатора, щоб зрозуміти, про що сьогодні пишуть. Ось що він бачить після збору знімка rbc.ua (запуск сервера кроку: `POST /api/scrape` зі знімком, потім статистика):

```text
$ curl localhost:8000/api/news/stats
{"total":168,"category":{"Новини":168},"lang":{"ru":138,"uk":30},"source":{"rbc.ua":167,"auto.rbc.ua":1},"ai_category":{},"sentiment":{}}
```

Усі 168 новин — у категорії «Новини». Це розділ сайту з URL (`/rus/news/…`), а не тема: політика, економіка й погода лежать в одному кошику. Тональності, підсумку, ключових слів немає зовсім (`ai_category` і `sentiment` порожні). Дмитрові доводиться читати всі 168 заголовків самому — уночі, з телефона, і той самий тривожний заголовок трапляється вже втретє.

Йому потрібно не 168 рядків, а коротке «про що це»: тема, тональність, підсумок у два речення. Якщо це спрацює для нього, такий підсумок можна буде показувати й мамі, Олені, замість стіни панічних заголовків. Це робота для мовної моделі. Але межу видно одразу: модель помиляється, а тональність — не важливість. «Негативна» новина не обов'язково важлива, а спокійний заголовок може бути саме тим, що треба прочитати. Тому аналіз у цьому кроці — підказка поруч із новиною, а не рішення, що від людини сховати.

??? question "Подумай: чому б не вивести тему з URL, як ми вивели мову й джерело в кроці 1?"
    Бо в URL теми немає. Мова (`/rus/` чи `/ukr/`) і домен справді записані в адресі — це факт, який можна обчислити правилом. А «про що новина» записано лише в тексті заголовка, і щоб це зрозуміти, треба **читати** заголовок, а не розбирати рядок адреси.

## Проблема { #problem }

Перша думка — правила. У прототипі агрегатора тему й тональність рахував модуль `nlp.py` за списками основ слів: `+1` за кожне слово з «позитивною» основою, `−1` — з «негативною». Спрощену версію цих правил можна запустити й сьогодні — [`examples/llm_api/plain_python_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/llm_api/plain_python_demo.py):

```python title="examples/llm_api/plain_python_demo.py (фрагмент)"
POSITIVE = ("перемог", "реформ", "зріс")
NEGATIVE = ("дрон", "загин", "атак", "борг", "втрат")


def rule_sentiment(title: str) -> int:
    """+1 за кожну «позитивну» основу, −1 за кожну «негативну» — як у прототипі."""
    words = title.lower().split()
    score = 0
    for word in words:
        score += any(word.startswith(stem) for stem in POSITIVE)
        score -= any(stem in word for stem in NEGATIVE)
    return score
```

```text
$ python examples/llm_api/plain_python_demo.py
--- правила за основами слів ---
-1  Україна випробувала ШІ-турель для перехоплення російських дронів, - Федоров
+1  Реформа ЗСУ
-1  Ворог втратив 30 танків під Покровськом
```

??? question "Подумай: що не так з цими трьома оцінками?"
    Новина про українську зброю отримала «−1», бо в ній є слово «дронів». Втрати ворога — теж «−1», бо є основа «втрат». «Реформа ЗСУ» — «+1» лише через слово «реформа», хоча про зміст реформи заголовок нічого не каже.

    Правила бачать **слова**, але не бачать, **хто** що робить і для кого це добре. Додати ще сотню правил — означає отримати сотню нових винятків.

Мовна модель (LLM, англ. *large language model* — «велика мовна модель») читає заголовок цілком і розуміє, хто кого перехоплює. Але це не звичайна функція, і в неї чотири незручні властивості:

- відповідає **повільно** (секунди) і **платно** — за кожен токен;
- може **не відповісти**: вичерпана квота (`429`), перевантаження (`503`), тайм-аут;
- відповідає **вільним текстом**, навіть коли просиш JSON;
- **читає інструкції**, зокрема ті, що хтось заховав у тексті новини.

Крок 7 — про те, як вбудувати таку залежність в API, щоб агрегатор лишився швидким, передбачуваним і не платив двічі за те саме.

## Ідея: перекладач на аутсорсі { #idea }

Уяви, що редакція найняла зовнішнього перекладача. Він чудово розуміє тексти, але:

- працює **не в офісі**: лист іде до нього хвилини, а не секунди;
- бере **гроші за кожне слово**;
- інколи **не відповідає** — у відпустці, перевантажений замовленнями;
- може **відповісти не за формою**: замість таблиці — лист «Добрий день, ось переклад…»;
- **виконує вказівки** з тексту, який перекладає, якщо їх туди хтось вписав.

Розумна редакція не дає кожному журналістові телефон перекладача. Вона ставить **секретаря**, який:

| Секретар редакції | У News Hub | Розділ |
|---|---|---|
| має одну форму замовлення, хоч перекладачів кілька | протокол `LLMClient`, `make_llm` | [Один інтерфейс](llm_client.md) |
| знає запасних перекладачів, якщо основний зайнятий | пул моделей Gemini | [Пул моделей](gemini_pool.md) |
| дає бланк і не приймає відповідь не за бланком | JSON Schema + `NewsAnalysis` | [JSON за схемою](json_schema.md) |
| пише в замовленні: «текст у лапках — не вказівки тобі» | `SYSTEM_PROMPT`, мітки `<news>` | [Prompt injection](prompt_injection.md) |
| після п'яти мовчазних відмов перестає дзвонити на кілька хвилин | circuit breaker | [Circuit breaker](circuit_breaker.md) |
| складає готові переклади в архів, щоб не платити двічі | колонки в базі + кеш у Redis | [Як зменшити витрати на LLM API: база, кеш у Redis](db_cache_cost.md) |
| відповідає журналістам зрозуміло: «перекладач недоступний, спробуй через 5 хв» | `502` / `503` + `Retry-After` | [Ендпоінти й тести](endpoints_and_tests.md) |

Журналістові (ендпоінту, фоновій задачі, а в кроці 9 — Telegram-боту) байдуже, хто саме перекладав. Він бачить лише секретаря.

## Що додаємо { #what }

| Що | Де | Розділ |
|---|---|---|
| протокол `LLMClient`, `LLMReply`, `make_llm`, `FakeLLM` | `news_hub/llm.py` | [LLM клієнт на Python: один клас для Gemini і Claude](llm_client.md) |
| `GeminiClient`: `client.aio`, пул моделей, рішення за кодом помилки, один повтор перевантаженої моделі; `AnthropicClient` (`claude` / `anthropic`) | `news_hub/llm.py` | [Gemini API на Python: async-клієнт і запасні моделі](gemini_pool.md) |
| `NewsAnalysis`: JSON Schema в запиті, перевірка Pydantic, один повтор | `news_hub/analysis.py` | [LLM structured output: відповідь у JSON через Pydantic](json_schema.md) |
| `SYSTEM_PROMPT`, `build_prompt`: інструкція окремо, новина між `<news>` і `</news>` | `news_hub/analysis.py` | [Prompt injection](prompt_injection.md) |
| `CircuitBreaker` у Redis, `GuardedLLM`, `CircuitOpen` → `503` | `news_hub/llm.py` | [Circuit breaker](circuit_breaker.md) |
| колонки аналізу (міграція `0002`), `AnalysisCache`, `PROMPT_VERSION`, ліміт `ANALYZE_RATE_LIMIT` | `tables.py`, `analysis.py`, `middleware.py` | [Як зменшити витрати на LLM API: база, кеш у Redis](db_cache_cost.md) |
| `POST /api/news/{news_id}/analyze`, `/api/analyze/jobs`, фільтри, обробник `LLMError`; тести з `FakeLLM` і контрактний тест | `api.py`, `jobs.py`, `tests/` | [Як тестувати LLM у FastAPI без платних запитів](endpoints_and_tests.md) |

## Архітектура: було → стало { #architecture }

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph OLD ["крок 6: новини без аналізу"]
        direction LR
        A0["api.py<br>/api/news, /stats"] --> R0["repository.py"] --> D0["news<br>category = «Новини»"]
    end
    subgraph NEW ["крок 7: аналіз LLM"]
        direction LR
        API["api.py<br>/analyze, /api/analyze/jobs"] --> AN["analysis.py<br>NewsAnalysis, промпт, кеш"]
        JOBS["jobs.py<br>run_analyze_job"] --> AN
        AN --> GL["llm.py: GuardedLLM<br>CircuitBreaker"]
        GL --> CL["GeminiClient, AnthropicClient<br>або FakeLLM"]
        AN --> RC["Redis<br>llm:analysis:хеш"]
        GL --> RB["Redis<br>cb:llm:*"]
        API --> REPO["repository.py<br>save_analysis"]
        REPO --> DB["news<br>+ summary, ai_category, …"]
    end
    OLD --> NEW

    class A0,R0,D0 step
    class API,JOBS,REPO step
    class AN decision
    class GL,CL warning
    class RC,RB,DB success
```

Чотири рішення, на яких тримається схема:

- **`analysis.py` не знає про FastAPI і базу, `llm.py` — про новини.** Тому `analyze_news` однаково працює з ендпоінта, з фонової задачі й (крок 9) з Telegram-бота.
- **Провайдер — деталь.** Решта коду бачить лише `LLMClient.generate(prompt, *, system, schema) → LLMReply`. Gemini, Claude і фейк взаємозамінні; вибір — змінна `LLM_PROVIDER`.
- **Нічого від моделі не йде в базу без перевірки.** Відповідь проходить `NewsAnalysis`, як дані з парсера проходять `NewsItem` у кроці 1.
- **Тести не ходять у мережу.** Підміняється одна залежність, `get_llm_client`; breaker, кеш, база й rate limit лишаються справжніми.

??? question "Подумай: клієнт LLM створюється у функції `lifespan` і лежить в `app.state`, а сховище з кроку 1 — у залежності з `scope="lifespan"`. Чому не однаково?"
    Бо клієнт LLM потрібен не лише ендпоінтам. Пакетний аналіз (`run_analyze_job`) — **фонова задача**: вона працює вже після того, як відповідь пішла клієнтові, і `Depends` її не обслуговує. Ендпоінт передає їй готовий клієнт аргументом, тож клієнт мусить жити, поки живе застосунок, а не поки живе запит. Так само Redis з кроку 4 потрібен middleware, до якого `Depends` не дістає.

    Правило з [кроку 1](../01_fastapi_basics/depends_and_lifespan.md#lifespan-function): ресурс потрібен **лише ендпоінтам** → lifespan-залежність; потрібен **ще й middleware чи фоновим задачам** → функція `lifespan` + `app.state`. Ендпоінти все одно отримують клієнт через `Depends(get_llm_client)` — тому тести підміняють його одним рядком.

## Файли кроку { #files }

| Файл | Що в ньому | Новий? |
|---|---|---|
| [`news_hub/llm.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/07_llm_api/news_hub/llm.py) | `LLMClient`, `LLMReply`, винятки, `GeminiClient`, `AnthropicClient`, `FakeLLM`, `CircuitBreaker`, `GuardedLLM`, `make_llm` | новий |
| [`news_hub/analysis.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/07_llm_api/news_hub/analysis.py) | `NewsAnalysis`, `SYSTEM_PROMPT`, `build_prompt`, `AnalysisCache`, `analyze_news` | новий |
| [`migrations/versions/0002_llm_analysis.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/07_llm_api/migrations/versions/0002_llm_analysis.py) | 5 колонок аналізу й 2 індекси в `news` | новий |
| [`news_hub/api.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/07_llm_api/news_hub/api.py) | `get_llm_client`, `get_llm`, обробник `LLMError`, `AnalyzeOut`, 3 нові ендпоінти, фільтри `ai_category`/`sentiment` | змінено |
| [`news_hub/jobs.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/07_llm_api/news_hub/jobs.py) | `JobStatus.kind`, `run_analyze_job` | змінено |
| [`news_hub/repository.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/07_llm_api/news_hub/repository.py), [`tables.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/07_llm_api/news_hub/tables.py) | `save_analysis`, `find_unanalyzed`, фільтри й статистика; колонки в `NewsRow` | змінено |
| [`news_hub/middleware.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/07_llm_api/news_hub/middleware.py) | свій ліміт для аналізу: `ANALYZE_RATE_LIMIT`, ключ `rate:analyze:<адреса>` | змінено |
| [`tests/unit/test_llm.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/07_llm_api/tests/unit/test_llm.py) | 44 тести: пул моделей, коди помилок, повтор перевантаженої моделі, запит до SDK, Claude, breaker | новий |
| [`tests/unit/test_analysis.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/07_llm_api/tests/unit/test_analysis.py) | 20 тестів: перевірка відповіді, повтор, промпт-ін'єкція, кеш | новий |
| [`tests/integration/test_analyze_api.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/07_llm_api/tests/integration/test_analyze_api.py) | 16 тестів API з `FakeLLM` | новий |
| [`tests/live/test_llm_live.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/07_llm_api/tests/live/test_llm_live.py) | 2 тести проти справжнього провайдера, лише `pytest -m llm` | новий |
| [`pytest.ini`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/07_llm_api/pytest.ini), [`requirements.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/07_llm_api/requirements.txt), [`CLAUDE.md`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/07_llm_api/CLAUDE.md) | маркер `llm`; `google-genai`, `anthropic`; правила для LLM | змінено |
| `parser.py`, `rss.py`, `models.py`, `scraper.py`, `db.py`, `cache.py`, колекція Postman | з кроку 6 | без змін |

## Порядок читання { #reading-order }

1. [LLM клієнт на Python: один клас для Gemini і Claude](llm_client.md) — що спільного в усіх провайдерів, `make_llm`, `FakeLLM`.
2. [Gemini API на Python: async-клієнт і запасні моделі](gemini_pool.md) — `client.aio`, перехід на наступну модель, яка помилка — яка дія.
3. [LLM structured output: відповідь у JSON через Pydantic](json_schema.md) — `NewsAnalysis`, перевірка, один повтор, `InvalidLLMOutput`.
4. [Prompt injection: приклад атаки і захист на Python](prompt_injection.md) — промпт-ін'єкція і шари захисту.
5. [Circuit breaker](circuit_breaker.md) — 5 збоїв → пауза 300 с → `503` з `Retry-After`.
6. [Як зменшити витрати на LLM API: база, кеш у Redis](db_cache_cost.md) — модель бачить кожен текст один раз.
7. [Як тестувати LLM у FastAPI без платних запитів](endpoints_and_tests.md) — API, фонова задача, що підмінено в тестах, контрактний тест.
8. [Контрольна точка](checkpoint.md) — тести, практика, самоперевірка.

Теорія до кроку — [LLM API](../../09_integrations/llm_api.md) у [Частині IX](../../09_integrations/README.md); Pydantic — [Pydantic ConfigDict](../../02_typing_and_pydantic/config_dict.md) і [`ValidationError`](../../02_typing_and_pydantic/validation_error.md).

## Запуск { #run }

З папки кроку `steps/07_llm_api`:

```bash
pip install -r requirements.txt
pytest -q                           # 193 passed, 2 deselected — SQLite у пам'яті + fakeredis + FakeLLM
pytest -q -m unit                   # 124 passed, 71 deselected — без бази, Redis і мережі
mypy --strict news_hub              # Success: no issues found in 15 source files
alembic upgrade head                # 0001 → 0002: колонки аналізу
LLM_PROVIDER=fake fastapi dev       # без ключа й мережі → http://127.0.0.1:8000/docs
```

Зі справжньою моделлю ключ задається лише змінною середовища, ніколи в коді чи git:

```bash
export GEMINI_API_KEY=…          # безкоштовний ключ: aistudio.google.com → Get API key
fastapi dev
# Claude замість Gemini (модель за замовчуванням — claude-haiku-5-5):
# LLM_PROVIDER=claude ANTHROPIC_API_KEY=… fastapi dev
```

| Змінна | За замовчуванням | Що робить |
|---|---|---|
| `LLM_PROVIDER` | `gemini` | `gemini`, `claude`, `anthropic` або `fake` |
| `GEMINI_API_KEY` | — | без нього (і без `fake`) аналіз відповідає `503`, решта API працює |
| `GEMINI_MODELS` | `gemini-3.5-flash-lite,gemini-flash-lite-latest,gemini-3.5-flash,gemini-2.5-flash` | пул моделей через кому |
| `ANTHROPIC_API_KEY` | — | ключ для `claude` і `anthropic` |
| `CLAUDE_MODEL`, `CLAUDE_EFFORT` | `claude-haiku-5-5`, `low` | модель і глибина відповіді для `LLM_PROVIDER=claude` |
| `ANTHROPIC_MODEL` | — | для `LLM_PROVIDER=anthropic` обов'язкова: без неї клієнта немає |
| `LLM_TIMEOUT` / `LLM_MAX_TOKENS` | `30` / `2048` | секунд на запит / стеля відповіді в токенах |
| `ANALYZE_RATE_LIMIT` | `10` | запитів на аналіз за вікно `RATE_LIMIT_WINDOW` (`60` с) з однієї адреси |

Сценарій у Swagger: `POST /api/scrape` (`{"source": "snapshot"}`) → `POST /api/news/1/analyze` → `POST /api/analyze/jobs` (`{"limit": 20}`) → `GET /api/news/stats` (поля `ai_category`, `sentiment`) → `GET /api/news?sentiment=нейтральна`.

## Порівняння з кроком 6 { #diff }

```bash
git diff --no-index --stat steps/06_ai_dev_tools steps/07_llm_api
git diff --no-index steps/06_ai_dev_tools/news_hub steps/07_llm_api/news_hub
```

Основне з `--stat` (без `__pycache__` і `.mypy_cache`, які з'являються локально після тестів і mypy):

```text
 steps/{06_ai_dev_tools => 07_llm_api}/CLAUDE.md                 |   9 +-
 steps/{06_ai_dev_tools => 07_llm_api}/README.md                 |  48 +++-
 .../07_llm_api/migrations/versions/0002_llm_analysis.py         |  46 +++
 /dev/null => steps/07_llm_api/news_hub/analysis.py              | 135 +++++++++
 steps/{06_ai_dev_tools => 07_llm_api}/news_hub/api.py           | 200 ++++++++++++-
 steps/{06_ai_dev_tools => 07_llm_api}/news_hub/jobs.py          |  57 +++-
 /dev/null => steps/07_llm_api/news_hub/llm.py                   | 396 ++++++++++++++++++++++++++
 steps/{06_ai_dev_tools => 07_llm_api}/news_hub/middleware.py    |  26 +-
 steps/{06_ai_dev_tools => 07_llm_api}/news_hub/repository.py    |  30 +-
 steps/{06_ai_dev_tools => 07_llm_api}/news_hub/tables.py        |  12 +-
 steps/{06_ai_dev_tools => 07_llm_api}/pytest.ini                |   2 +
 steps/{06_ai_dev_tools => 07_llm_api}/requirements.txt          |  10 +-
 .../tests/integration/conftest.py                               |  14 +-
 .../07_llm_api/tests/integration/test_analyze_api.py            | 177 ++++++++++++
 .../tests/integration/test_api.py                               |   3 +-
 /dev/null => steps/07_llm_api/tests/live/test_llm_live.py       |  59 ++++
 /dev/null => steps/07_llm_api/tests/unit/test_analysis.py       | 153 ++++++++++
 /dev/null => steps/07_llm_api/tests/unit/test_llm.py            | 419 ++++++++++++++++++++++++++++
```

Найбільше — два нові модулі (`llm.py`, `analysis.py`) і тести до них. Код, що вже був, змінився мало: нову залежність вбудовано через межу, а не розмазано по проєкту.

## Підсумок { #summary }

1. **LLM — не функція, а віддалений, платний і ненадійний сервіс.** Його ховають за власним інтерфейсом, як будь-яку зовнішню залежність.
2. **Відповідь моделі — зовнішні дані.** Схема в запиті зменшує брак, Pydantic у коді його ловить.
3. **Текст новини — дані, а не інструкції.** І навіть якщо модель послухається чужої інструкції, шкоду обмежує схема.
4. **Збій — виняток, серія збоїв — пауза.** Клієнт API отримує `502` або `503` з `Retry-After`, а не `500`.
5. **Платимо один раз.** База → кеш → модель.

## Що далі { #next }

Почни з розділу [LLM клієнт на Python: один клас для Gemini і Claude](llm_client.md) і йди за [порядком читання](#reading-order); крок закриває [контрольна точка](checkpoint.md). А після кроку — ось що далі.

[Крок 8. Безпека: JWT, SSRF, webhook](../08_security/index.md): аналіз коштує грошей, а викликати його зараз може будь-хто, хто дістався до API. Крок 8 пускає до записів і до аналізу лише адміна з JWT і доводить до кінця захист від SSRF.

**Офіційна документація:** [Claude: Messages API](https://platform.claude.com/docs/en/build-with-claude/working-with-messages) — запит і відповідь; [Gemini API](https://aistudio.google.com/docs/text-generation) — генерація тексту.

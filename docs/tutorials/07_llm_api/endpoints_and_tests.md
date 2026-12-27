---
title: "Як тестувати LLM у FastAPI без платних запитів"
description: "Ендпоінти з мовною моделлю у FastAPI і тести до них: підміна однієї залежності на FakeLLM, помилки 502 і 503, аналіз пачкою у фоні, контрактний тест."
---

# Як тестувати LLM у FastAPI без платних запитів

**Коротко.** У тестах заміни лише сам виклик моделі на підробку зі сценарієм, а кеш, базу й запобіжник лиши справжніми. Тоді тести безкоштовні й перевіряють майже все. Помилки моделі перетворюй на `502` або `503` в одному обробнику. І тримай один тест, який звертається до справжнього API.

> Крок 7 · розділ 7 з 7. Код: [`news_hub/api.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/07_llm_api/news_hub/api.py), [`news_hub/jobs.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/07_llm_api/news_hub/jobs.py), тести: [`tests/integration/test_analyze_api.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/07_llm_api/tests/integration/test_analyze_api.py), [`tests/live/test_llm_live.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/07_llm_api/tests/live/test_llm_live.py).
> Приклад: [`examples/llm_api/api_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/llm_api/api_demo.py).
> Теорія: [Залежності](../../03_fastapi_core/dependencies.md), [`lifespan` і lifespan-залежності](../../03_fastapi_core/dependencies_lifecycle.md#lifespan-deps), [Частина VII. Тестування](../../07_testing/README.md).

> **Що ти винесеш з цього розділу.** Ти виведеш усе з попередніх розділів в API: аналіз однієї новини, пакетний аналіз у фоні, фільтри й статистику. Ти перетвориш винятки шару LLM на зрозумілі HTTP-коди одним обробником, без жодного `try` в ендпоінтах. А ще побачиш, як тести підміняють **одну** залежність і лишають справжніми breaker, кеш і базу, і навіщо потрібен один тест, що все-таки ходить до Google — без ключа й без грошей.

## Задача { #task }

Усе з попередніх розділів треба вивести в API: аналіз однієї новини, пакетний аналіз у фоні, фільтри й статистику за темою й тональністю. Помилки LLM мають ставати зрозумілими HTTP-кодами, а не `500`. І все це — з тестами, які не ходять у мережу й не витрачають квоту.

## Спершу — простий Python { #plain-python }

Як обробити помилку моделі в ендпоінті? Перше, що спадає на думку, — `try` прямо в ньому:

```python
@app.post("/api/news/{news_id}/analyze")
async def analyze(...):
    try:
        result = await analyze_news(row.title, llm, cache)
    except CircuitOpen as error:
        raise HTTPException(503, str(error), headers={"Retry-After": str(error.retry_after)})
    except InvalidLLMOutput as error:
        raise HTTPException(502, f"невалідна відповідь моделі: {error}")
    except LLMUnavailable as error:
        raise HTTPException(502, f"провайдер LLM недоступний: {error}")
    ...
```

??? question "Подумай: у кроці 9 той самий аналіз викликатимуть ще й з пакетного ендпоінта та бота. Що станеться з цим `try`?"
    Його скопіюють. Тричі. А потім хтось додасть новий виняток (скажімо, `InvalidLLMOutput` від відмови Claude) і оновить лише одну копію — і одне з місць почне віддавати `500`. Обробка помилок «як перетворити виняток на HTTP» — це правило **застосунку**, а не окремого ендпоінта. FastAPI має для цього обробник винятків.

## Ідея: диспетчерська { #idea }

У таксопарку водій не пише кожному клієнтові окремо, чому запізнюється. Він повідомляє диспетчерську коротким кодом: «пробка», «зламався», «не можу знайти адресу». Диспетчерська сама знає, що відповісти клієнтові на кожен код.

| Таксопарк | News Hub |
|---|---|
| водій повідомляє код події | `analyze_news` кидає `LLMUnavailable`, `InvalidLLMOutput`, `CircuitOpen` |
| диспетчерська з таблицею відповідей | `@app.exception_handler(LLMError)` |
| «машина буде за 10 хвилин» | `503` + `Retry-After` |
| навчання нового водія на тренажері | тести з `FakeLLM` |
| один справжній рейс перед зміною | контрактний тест проти справжнього API |

## Зміна 1: ендпоінти { #endpoints }

| Запит | Відповідь |
|---|---|
| `POST /api/news/{news_id}/analyze` | `200` `AnalyzeOut`: `source` (`db` / `cache` / `llm`), `model`, токени, `analysis`; `404`, `429`, `502`, `503` |
| `POST /api/news/{news_id}/analyze?force=true` | аналіз заново |
| `POST /api/analyze/jobs` `{"limit": 20}` | `202` + `job_id`: неаналізовані новини у фоні, по одній; `limit` — від 1 до 200 |
| `GET /api/analyze/jobs/{job_id}` | `queued` → `running` → `done` / `failed`; `news_found`, `news_analyzed`, `news_failed`; `404` для чужої або задачі збору |
| `GET /api/news?ai_category=Політика&sentiment=негативна` | фільтри за аналізом; значення поза переліком → `422` |
| `GET /api/news/stats` | + `ai_category`, `sentiment` (лише проаналізовані) |

```python title="news_hub/api.py (фрагмент)"
class AnalyzeOut(BaseModel):
    news_id: int = Field(description="id новини, яку аналізували")
    source: Literal["db", "cache", "llm"] = Field(description="db — уже був у базі; cache — з Redis; llm — новий виклик")
    model: str | None = Field(description="яка модель відповіла (None — без виклику)")
    input_tokens: int = Field(default=0, description="токенів у запиті до моделі; 0 — моделі не викликали")
    output_tokens: int = Field(default=0, description="токенів у відповіді моделі")
    analyzed_at: datetime = Field(description="коли зроблено аналіз")
    analysis: NewsAnalysis = Field(description="результат: summary, category, sentiment, keywords")


class AnalyzeJobRequest(BaseModel):
    limit: int = Field(20, ge=1, le=200, description="скільки неаналізованих новин обробити")
```

`NewsAnalysis` тут працює втретє: у запиті до моделі (схема), у перевірці відповіді й у відповіді нашого API (`/docs` показує ту саму схему).

Фільтри — звичайні query-параметри з `Annotated`, а тип — той самий `Literal`, що в схемі для моделі:

```python title="news_hub/api.py — GET /api/news (фрагмент)"
    ai_category: Annotated[Topic | None, Query(description="тема за аналізом LLM")] = None,
    sentiment: Annotated[Sentiment | None, Query(description="тональність за аналізом LLM")] = None,
```

## Зміна 2: клієнт LLM — дві залежності { #deps }

```python title="news_hub/api.py (фрагмент)"
def get_llm_client(request: Request) -> LLMClient:
    """Клієнт провайдера з lifespan. Тести підміняють саме цю залежність (FakeLLM)."""
    llm: LLMClient | None = request.app.state.llm
    if llm is None:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE,
                            detail="LLM не налаштовано: задай GEMINI_API_KEY (або LLM_PROVIDER=claude + "
                                   "ANTHROPIC_API_KEY)")
    return llm


def get_llm(client: Annotated[LLMClient, Depends(get_llm_client)], redis: RedisDep) -> LLMClient:
    """Будь-який клієнт — лише через breaker."""
    return GuardedLLM(client, CircuitBreaker(redis))


LLMDep = Annotated[LLMClient, Depends(get_llm)]
```

- **`get_llm_client`** дістає клієнта з `app.state.llm`, куди його поклав `lifespan` ([розділ 1](llm_client.md#make-llm)). Немає клієнта — `503` одразу, ще до ендпоінта.
- **`get_llm`** загортає його в breaker. Ендпоінти просять лише `LLMDep`.

Чому клієнт в `app.state`, а не в lifespan-залежності, як сховище кроку 1? Ендпоінт `start_analyze_job` передає клієнта у **фонову задачу**, яка працює після відповіді й поза `Depends`. Отже, клієнт мусить жити весь час роботи застосунку, а створюватись і закриватись — у функції `lifespan`. `Depends(get_llm_client)` лише дістає його звідти — і цього досить, щоб тести підмінили клієнта одним рядком.

??? question "Подумай: тест може підмінити або `get_llm_client`, або `get_llm`. Яку обрати і чому?"
    `get_llm_client`. Тоді `FakeLLM` стоїть **на межі** з провайдером, а все між межею й відповіддю — `GuardedLLM`, справжній `CircuitBreaker` на тестовому Redis, кеш, база — лишається справжнім. Тест `test_breaker_opens_503_with_retry_after` перевіряє справжній breaker, а не його імітацію. Підміна `get_llm` вимкнула б breaker, і такий тест перевіряв би лише, що фейк відповідає.

## Зміна 3: помилки LLM → HTTP одним обробником { #errors }

```python title="news_hub/api.py (фрагмент)"
@app.exception_handler(LLMError)
async def llm_error_handler(request: Request, error: Exception) -> JSONResponse:
    """Помилки LLM → HTTP: відкритий breaker — 503 з Retry-After; збій провайдера чи невалідна відповідь — 502."""
    if isinstance(error, CircuitOpen):
        return JSONResponse(status_code=503, headers={"Retry-After": str(error.retry_after)},
                            content={"detail": str(error)})
    reason = "невалідна відповідь моделі" if isinstance(error, InvalidLLMOutput) else "провайдер LLM недоступний"
    return JSONResponse(status_code=502, content={"detail": f"{reason}: {error}"})
```

Обробник зареєстровано на **базовий** клас `LLMError` — тому він ловить усі три підкласи.

| Виняток | Код | Чому |
|---|---|---|
| `LLMUnavailable` | `502 Bad Gateway` | сервер, до якого ми звертались, не відповів або відповів помилкою |
| `InvalidLLMOutput` | `502 Bad Gateway` | відповів, але двічі не за схемою, відмовився чи обрізав відповідь |
| `CircuitOpen` | `503` + `Retry-After` | зараз не викликаємо; клієнт знає, коли повторити |
| немає клієнта (`get_llm_client`) | `503` | LLM не налаштовано |

??? question "Подумай: чому жоден з них не `500 Internal Server Error`?"
    `500` означає «зламався **наш** код». А тут наш код відпрацював правильно: зовнішній сервіс не відповів (`502` — «шлюз отримав погану відповідь від сервера за ним») або ми свідомо його не викликаємо (`503` — «тимчасово недоступно»). Різні коди дають клієнтові різні дії: на `503` з `Retry-After` — зачекати; на `500` — писати розробникам.

Запуск — модель двічі відповіла не за схемою (`api_demo.py`):

```text
--- двічі невалідна відповідь → 502 ---
WARNING news_hub: fake: невалідна відповідь (1 помилок) — повтор
502 {'detail': 'невалідна відповідь моделі: fake: відповідь не пройшла перевірку двічі: 4 помилок'}
```

Ендпоінти про ці винятки не знають — вони просто летять з `analyze_news` і `get_llm_client`.

## Шлях одного запиту { #flow }

```mermaid
sequenceDiagram
    participant C as клієнт
    participant M as middleware
    participant E as analyze()
    participant DB as база
    participant R as Redis
    participant B as GuardedLLM
    participant G as Gemini API

    C->>M: POST /api/news/7/analyze
    M->>R: INCR rate:analyze:адреса
    M->>E: запит (ліміт не вичерпано)
    E->>DB: SELECT news WHERE id = 7
    alt analyzed_at є
        E-->>M: 200 source=db
    else ще не аналізували
        E->>R: GET llm:analysis:хеш
        alt є в кеші
            E->>DB: UPDATE news (analyzed_at, …)
        else промах
            E->>B: generate(prompt, system, NewsAnalysis)
            B->>R: TTL cb:llm:open
            B->>G: generate_content (модель 1, 2, …)
            G-->>B: JSON
            B-->>E: LLMReply
            E->>E: NewsAnalysis.model_validate_json
            E->>R: SET llm:analysis:хеш EX 7 днів
            E->>DB: UPDATE news (analyzed_at, …)
        end
        E-->>M: 200 source=llm або cache
    end
    M->>R: INCR news:version (після COMMIT)
    M-->>C: 200
```

Останній крок — інвалідація кешу стрічки з кроку 4: шлях `/api/news/{news_id}/analyze` починається з `/api/news`, тож після успішного `POST` middleware `invalidate_cache` збільшує `news:version`, і `GET /api/news` уже показує аналіз (тест `test_analyze_invalidates_list_cache`).

## Зміна 4: пакетний аналіз у фоні { #job }

```python title="news_hub/jobs.py (фрагмент)"
async def run_analyze_job(job_id: str, llm: LLMClient, limit: int, redis: Redis,
                          session_factory: async_sessionmaker[AsyncSession]) -> None:
    """Аналізує до `limit` новин без аналізу — по одній (безкоштовна квота Gemini — кілька запитів за хвилину).

    Кожна новина комітиться окремо: збій на 30-й не скасовує 29 уже оплачених аналізів.
    Відкритий breaker зупиняє задачу — решта новин однаково отримала б 503.
    """
    jobs, cache = JobStore(redis), AnalysisCache(redis)
    await jobs.update(job_id, status="running")
    analyzed = failed = 0
    try:
        async with session_factory() as session:
            repo = NewsRepository(session)
            rows = await repo.find_unanalyzed(limit)
            await jobs.update(job_id, news_found=len(rows))
            for row in rows:
                try:
                    result = await analyze_news(row.title, llm, cache)
                except CircuitOpen:
                    raise
                except LLMError as error:                  # одна новина не вдалась — ідемо далі
                    failed += 1
                    logger.warning("analyze job %s: новина %s — %s", job_id, row.id, error)
                    continue
                await repo.save_analysis(row, result.analysis)
                await session.commit()
                analyzed += 1
                await jobs.update(job_id, news_analyzed=analyzed, news_failed=failed)
        await jobs.update(job_id, status="done", news_analyzed=analyzed, news_failed=failed, finished_at=_now())
    except Exception as error:
        logger.exception("analyze job %s failed", job_id)
        await jobs.update(job_id, status="failed", news_analyzed=analyzed, news_failed=failed,
                          error=f"{type(error).__name__}: {error}", finished_at=_now())
    finally:
        if analyzed:
            await NewsCache(redis).invalidate()            # стрічка й статистика тепер з аналізом
```

- **Своя сесія** (`session_factory`), як у фоновому зборі кроку 4: сесія запиту вже закрита.
- **`COMMIT` після кожної новини**: збій посередині не скасовує вже оплачені аналізи.
- **Одна новина не вдалась** (`LLMUnavailable`, `InvalidLLMOutput`) — `news_failed += 1`, далі.
- **`CircuitOpen` зупиняє задачу**: решта новин однаково отримала б відмову.
- `JobStatus.kind` — `"analyze"` або `"scrape"`: `GET /api/analyze/jobs/{job_id}` для задачі збору відповідає `404`.

??? question "Подумай: провайдер лежить, `limit=20`. Скільки разів задача викличе модель і чим закінчиться?"
    Задача, коли провайдер лежить (`api_demo.py`: `FakeLLM` з п'ятьма `LLMUnavailable`; трасу винятку скорочено до останнього рядка):

    ```text
    --- фонова задача, коли провайдер лежить ---
    WARNING news_hub: analyze job ff4739198410: новина 1 — моделі Gemini зараз недоступні
    WARNING news_hub: analyze job ff4739198410: новина 2 — моделі Gemini зараз недоступні
    WARNING news_hub: analyze job ff4739198410: новина 3 — моделі Gemini зараз недоступні
    WARNING news_hub: analyze job ff4739198410: новина 4 — моделі Gemini зараз недоступні
    ERROR news_hub: breaker: відкрито після 5 збоїв на 300 с
    WARNING news_hub: analyze job ff4739198410: новина 5 — моделі Gemini зараз недоступні
    ERROR news_hub: analyze job ff4739198410 failed
    news_hub.llm.CircuitOpen: LLM тимчасово вимкнено після серії збоїв; спробуй через 300 с
    {'status': 'failed', 'news_found': 20, 'news_analyzed': 0, 'news_failed': 5, 'error': 'CircuitOpen: LLM тимчасово вимкнено після серії збоїв; спробуй через 300 с'}
    provider calls: 5
    ```

    П'ять разів. П'ять новин не вдались, на шостій breaker уже відкритий — задача `failed`, а 15 новин (шосту й ще 14) модель не бачила. Без breaker задача пройшла б увесь пул для кожної з 20 новин.

## Результат: увесь сценарій через HTTP { #result }

Сервер кроку з `LLM_PROVIDER=fake`, SQLite після `alembic upgrade head`, Redis 7:

```text
$ curl -X POST localhost:8000/api/scrape -H 'content-type: application/json' -d '{"source":"snapshot"}'
{"source":"snapshot","mode":"async","total_time":0.0,"pages":[],"news_found":168,"news_valid":168,"news_saved":168,"news_total":168,"rejected":[]}
$ curl -X POST localhost:8000/api/news/1/analyze
{"news_id":1,"source":"llm","model":"fake","input_tokens":11,"output_tokens":24,"analyzed_at":"2026-12-16T11:10:29.635618Z","analysis":{"summary":"Реформа ЗСУ","category":"Інше","sentiment":"нейтральна","keywords":["реформа"]}}
$ curl -X POST localhost:8000/api/analyze/jobs -H 'content-type: application/json' -d '{"limit":5}'
{"job_id":"aa1ffd0e089c","kind":"analyze","status":"queued","source":"db","mode":"fake","news_found":0,"news_saved":0,"news_analyzed":0,"news_failed":0,"error":null,"created_at":"2026-12-16T11:10:29+00:00","finished_at":null}
$ curl localhost:8000/api/analyze/jobs/aa1ffd0e089c
{"job_id":"aa1ffd0e089c","kind":"analyze","status":"done","source":"db","mode":"fake","news_found":5,"news_saved":0,"news_analyzed":5,"news_failed":0,"error":null,"created_at":"2026-12-16T11:10:29+00:00","finished_at":"2026-12-16T11:10:29+00:00"}
$ curl localhost:8000/api/news/stats
{"total":168,"category":{"Новини":168},"lang":{"ru":138,"uk":30},"source":{"rbc.ua":167,"auto.rbc.ua":1},"ai_category":{"Інше":6},"sentiment":{"нейтральна":6}}
$ curl -G localhost:8000/api/news --data-urlencode "sentiment=дуже погана"
{"detail":[{"type":"literal_error","loc":["query","sentiment"],"msg":"Input should be 'позитивна', 'нейтральна' or 'негативна'","input":"дуже погана","ctx":{"expected":"'позитивна', 'нейтральна' or 'негативна'"}}]}
```

- Новина 1 проаналізована окремо, задача взяла наступні 5 без аналізу — у статистиці `6`.
- У статусі задачі `mode` — назва провайдера (`llm.name`), `source` — `"db"`: аналізуються новини з бази.
- Фільтр `sentiment` має тип `Sentiment`, тож значення поза переліком — `422` ще до запиту в базу.
- `FakeLLM` без сценарію відповідає «Інше / нейтральна» — щоб ендпоінти, фронтенд і бот можна було розробляти без ключа й мережі. З `GEMINI_API_KEY` той самий запит повертає справжній аналіз.

## Тести: що справжнє, а що підмінене { #tests }

| Шар | Файл | Тестів | Що підмінено | Що перевіряє |
|---|---|---:|---|---|
| unit | `tests/unit/test_llm.py` | 44 | HTTP-виклик SDK (`client.aio.models`, `messages`) | пул моделей, коди помилок, повтор перевантаженої моделі, тайм-аути, що йде в запит, Claude (`stop_reason`, короткі причини); breaker на fakeredis |
| unit | `tests/unit/test_analysis.py` | 20 | `FakeLLM` | перевірка відповіді, повтор, промпт-ін'єкція, кеш, `PROMPT_VERSION` |
| integration | `tests/integration/test_analyze_api.py` | 16 | `FakeLLM` через `dependency_overrides[get_llm_client]` | API, база, кеш, breaker → `503`, rate limit, фонова задача |
| live | `tests/live/test_llm_live.py` | 2 | нічого | справжній провайдер; лише `pytest -m llm` |

Фікстура підміняє клієнт і дає тесту сценарій:

```python title="tests/integration/conftest.py (фрагмент)"
@pytest.fixture
def fake_llm() -> Iterator[FakeLLM]:
    """Крок 7: клієнт LLM для API — FakeLLM зі сценарієм: fake_llm.replies.extend([...]); виклики — fake_llm.calls."""
    fake = FakeLLM()
    app.dependency_overrides[get_llm_client] = lambda: fake
    yield fake
    app.dependency_overrides.pop(get_llm_client, None)
```

А фікстура `client` після старту застосунку ставить `app.state.llm = FakeLLM()` — навіть з `GEMINI_API_KEY` у середовищі звичайний прогін не зробить жодного платного виклику.

```python title="tests/integration/test_analyze_api.py (фрагмент)"
def test_breaker_opens_503_with_retry_after(client: TestClient, fake_llm: FakeLLM) -> None:
    news_id = create(client)
    fake_llm.replies.extend([LLMUnavailable("503")] * 5)
    statuses = [client.post(f"/api/news/{news_id}/analyze").status_code for _ in range(6)]
    assert statuses == [502] * 5 + [503]
    blocked = client.post(f"/api/news/{news_id}/analyze")
    assert 0 < int(blocked.headers["Retry-After"]) <= 300
    assert len(fake_llm.calls) == 5                               # після відкриття провайдера не чіпаємо
```

`pytest.ini` виключає `llm` зі звичайного прогону:

```ini title="pytest.ini (фрагмент)"
markers =
    unit: швидкі тести однієї функції чи класу — без бази, Redis і мережі
    integration: API разом з базою й Redis
    llm: справжні виклики LLM (потрібен ключ, витрачає квоту) — лише pytest -m llm
addopts = -m "not llm"
```

```text
$ pytest -q -p no:cacheprovider
........................................................................ [ 37%]
........................................................................ [ 74%]
.................................................                        [100%]
193 passed, 2 deselected in 7.29s
$ mypy --strict news_hub
Success: no issues found in 15 source files
```

`2 deselected` — два тести `tests/live/`. У кроці 6 було 113 тестів, стало 193: +44 `test_llm.py`, +20 `test_analysis.py`, +16 `test_analyze_api.py`.

## Контракт з провайдером { #contract }

`FakeLLM` перевіряє **наш** код, але не те, чи приймає провайдер **наш запит**. Фейк прийме будь-яку схему, будь-які параметри.

??? question "Подумай: як перевірити, що Google приймає наш запит, не маючи ключа і не платячи?"
    Скористатися порядком перевірок на боці Google: він перевіряє **структуру** запиту раніше за ключ. Невірна схема — `400` про запит; правильна — `400 API key not valid`. Тобто невалідний ключ — це безкоштовний спосіб дізнатися, що решта запиту правильна.

```python title="tests/live/test_llm_live.py (фрагмент)"
@pytest.mark.asyncio
async def test_gemini_accepts_request_shape(caplog: pytest.LogCaptureFixture) -> None:
    """Невалідний ключ → запит дійшов до перевірки ключа, тобто схема й параметри Google прийняв.

    Текст відповіді Google — лише в лозі: у винятку (і далі в API та боті) — коротка причина з кодом."""
    client = GeminiClient(api_key="invalid-key-for-contract-test", models=["gemini-2.5-flash"])
    with pytest.raises(LLMUnavailable) as error:
        try:
            await client.generate(build_prompt("Нацбанк знизив облікову ставку"), system=SYSTEM_PROMPT,
                                  schema=NewsAnalysis)
        finally:
            await client.aclose()                                # інакше aiohttp-сесія переживе цикл подій
    assert "API key not valid" in caplog.text and str(error.value) == "gemini відхилив запит (400)"
```

Тест перевіряє дві речі: Google дійшов до перевірки ключа (у **журналі** — «API key not valid») і назовні пішла лише коротка причина (у **винятку** — «gemini відхилив запит (400)»).

Без ключа, але з мережею: контрактний тест проходить, а тест справжньої відповіді пропускається:

```text
$ pytest -q -p no:cacheprovider -m llm
1 passed, 1 skipped, 193 deselected, 1 warning in 2.19s
```

Журнал контрактного тесту (`-o log_cli=true`):

```text
WARNING  news_hub:llm.py:159 gemini gemini-2.5-flash → 400 за 0.2 с: API key not valid. Please pass a valid API key.
```

З ключем `test_real_model_answers_valid_analysis` аналізує три заголовки знімка й перевіряє не текст (він щоразу інший), а контракт: відповідь проходить `NewsAnalysis`, токени більші за нуль. Навіщо контрактний тест — у [«Знайди помилку»](checkpoint.md#find-bug).

## Мінімальні версії залежностей { #min-versions }

```text title="requirements.txt (нове й змінене)"
typing-extensions>=4.16  # Pydantic 2.14 вимагає 4.16 (anthropic 1.x — 4.14)
aiohttp>=3.10.10       # крок 7: google-genai звертається до aiohttp.ClientConnectorDNSError (з 3.10.10)
google-genai>=1.39     # крок 7: Gemini (client.aio + aclose, response_json_schema)
anthropic>=2.19        # крок 7: Claude (LLM_PROVIDER=claude: Haiku 5.5, output_config.effort) — перевірено з 2.19.0
httpx>=0.28.1          # HTTP-клієнт у прикладах (google-genai потребує ≥ 0.28.1)
httpx2>=2.0            # TestClient у Starlette 1.x (старіші версії беруть httpx); клієнт anthropic 1.x
```

Кожну межу знайшов прогін на мінімальних версіях:

| Межа | Що ламалось нижче |
|---|---|
| `google-genai>=1.39` | до 1.22 немає `response_json_schema` у `GenerateContentConfig`; до 1.39 — `client.aio.aclose()` (закриття HTTP-сесії в `lifespan`) |
| `aiohttp>=3.10.10` | `google-genai` при помилці запиту звертається до `aiohttp.ClientConnectorDNSError` — з aiohttp 3.10.0–3.10.9 замість `LLMUnavailable` вилітав `AttributeError`. Знайшов **контрактний тест** на мінімальних версіях: з `FakeLLM` і моком SDK до цього коду справа не доходить |
| `anthropic>=2.19` | версія, на якій перевірено клієнт Claude (`output_config` з `effort`) |
| `httpx>=0.28.1`, `typing-extensions>=4.16` | вимоги самих бібліотек: `httpx` — `google-genai`, `typing-extensions` — Pydantic 2.14. Нижча межа у файлі не помилка встановлення, а неправда: `uv` однаково поставить вимогу бібліотеки |

Мінімальні версії в CI — [крок 12](../12_ci_cd/index.md).

## Типові помилки { #mistakes }

| Помилка | Наслідок | Як правильно |
|---|---|---|
| `try`/`except` у кожному ендпоінті | копії розходяться, десь — `500` | один `exception_handler(LLMError)` |
| підміняти `get_llm` у тестах | breaker не перевіряється | підміняти `get_llm_client` |
| тести з `GEMINI_API_KEY` у середовищі ходять у мережу | платні виклики в CI | `app.state.llm = FakeLLM()` у фікстурі, `addopts = -m "not llm"` |
| довіряти лише фейку | запит, який Google відхиляє, проходить усі тести | контрактний тест |
| пакетний аналіз однією транзакцією | збій на 30-й новині скасовує 29 оплачених | `COMMIT` після кожної |

## Правило { #rule }

!!! tip "Правило"
    Зовнішній сервіс у тестах підміняй на межі (одна залежність, `get_llm_client`), а все між межею й відповіддю — breaker, кеш, база, rate limit — лишай справжнім. Помилки сервісу перетворюй на HTTP в одному обробнику (`502` / `503`, не `500`). І тримай хоча б один контрактний тест проти справжнього API: фейк приймає будь-який запит.

## Підсумок { #summary }

1. **Три нові ендпоінти** + фільтри й статистика; `NewsAnalysis` — і в схемі для моделі, і у відповіді API.
2. **`get_llm_client` → `get_llm`:** клієнт з `app.state` (бо потрібен і фоновій задачі), загорнутий у breaker.
3. **Один обробник `LLMError`:** `502` для «не відповів / відповів не те», `503` + `Retry-After` для відкритого breaker.
4. **Пакетний аналіз:** своя сесія, `COMMIT` на кожну новину, зупинка на `CircuitOpen`.
5. **Тести:** 80 нових, жодного платного виклику; контрактний тест — без ключа, з мережею.

## Перевір себе { #check }

1. Чому обробник зареєстровано на `LLMError`, а не на кожен підклас окремо?
2. Що станеться з пакетною задачею, якщо одна новина отримає `InvalidLLMOutput`?
3. Чому `GET /api/analyze/jobs/{job_id}` для задачі збору відповідає `404`?
4. Що доводить контрактний тест, якщо він не отримує жодної відповіді моделі?

??? success "Відповіді"

    1. Один обробник ловить усі підкласи; новий підклас не потребує нової реєстрації.
    2. `news_failed += 1`, задача йде далі; зупиняє її лише `CircuitOpen`.
    3. Обробник перевіряє `job.kind != "analyze"`: це інший тип задачі.
    4. Що Google прийняв структуру запиту (схему, параметри) і дійшов до перевірки ключа; інакше `400` був би про запит.

**Далі:** [Контрольна точка](checkpoint.md).

**Офіційна документація:** [Testing Dependencies with Overrides](https://fastapi.tiangolo.com/uk/advanced/testing-dependencies/) — `dependency_overrides`; [Background Tasks](https://fastapi.tiangolo.com/uk/tutorial/background-tasks/) — робота після відповіді.

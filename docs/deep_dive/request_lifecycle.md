---
title: "FastAPI request lifecycle: шлях запиту до бази й назад"
description: "Що відбувається з одним запитом у FastAPI: nginx, порядок middleware, залежності, ендпоінт, UPDATE і COMMIT, скидання кешу, заголовки й журнал."
---

# FastAPI request lifecycle: шлях запиту до бази й назад

**Коротко.** Запит проходить nginx, middleware, залежності й лише потім ендпоінт, а відповідь іде тим самим шляхом назад. У цьому проєкті `UPDATE` і `COMMIT` виконуються після ендпоінта: він лише змінює об'єкт у пам'яті. Скидання кешу, заголовки безпеки й рядок журналу додаються вже по дорозі назад.

> News Hub Deep Dive · сторінка 2 з 6. Код: [`news_hub/api.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/12_ci_cd/news_hub/api.py),
> [`news_hub/middleware.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/12_ci_cd/news_hub/middleware.py),
> [`news_hub/db.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/12_ci_cd/news_hub/db.py),
> [`nginx/nginx.conf`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/12_ci_cd/nginx/nginx.conf).
> Запуск: [`examples/deep_dive/trace_run.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/deep_dive/trace_run.py).
> Теорія: [Залежності і lifespan](../03_fastapi_core/dependencies_lifecycle.md), [Частина VI](../06_middleware_cache_jobs/README.md).

> **Що ти винесеш з цієї сторінки.** Ти пройдеш разом з одним запитом увесь шлях — від nginx до COMMIT і назад —
> і на кожному кроці побачиш справжні дані: заголовки, рядки журналу, SQL, ключі Redis. Ти зрозумієш, у якому
> порядку виконуються middleware і залежності і чому саме так, звідки береться кожен код відповіді, що
> відбувається вже **після** відповіді, і як знайти один запит у журналі серед тисяч.

## Задача { #task }

Адмінка News Hub. Дмитро помітив, що новина «Реформа ЗСУ» стоїть у категорії «Новини», хоча це
політика. Він натискає «Зберегти» — і фронтенд надсилає `PATCH /api/news/1` з тілом
`{"category": "Політика"}`. Через 15 мілісекунд він бачить оновлену новину.

Що сталося за ці 15 мілісекунд? Кожна частина шляху з'являлась в окремому кроці: middleware — у кроці 4, сесія на
запит — у кроці 3, `AdminDep` — у кроці 8, nginx — у кроці 11. Тут — увесь шлях разом, для одного запиту, у тому
порядку, у якому його виконує фінальна версія.

??? question "Подумай: перш ніж читати далі, спробуй назвати, що з цього списку відбувається **до** виклику функції `update_news`, а що — **після**: перевірка токена, запис у журнал, `UPDATE news`, `COMMIT`, скидання кешу, заголовки безпеки."
    **До**: старт таймера журналу, перевірка ліміту (для `PATCH` — ні), перевірка токена, відкриття сесії й
    `SELECT` новини (щоб передати її в ендпоінт уже готовою), розбір тіла.

    **Після**: `UPDATE` і `COMMIT` (так, після! ендпоінт лише змінює об'єкт у пам'яті), скидання кешу, заголовки
    безпеки, рядок журналу.

    Якщо ти поставив `UPDATE` «всередину» ендпоінта — це найчастіша помилка в уявленні про SQLAlchemy. Чому
    `UPDATE` іде пізніше і чому це добре — побачиш у кроці 7 трасування нижче.

Кожен рядок журналу на цій сторінці — з одного запуску
[`trace_run.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/deep_dive/trace_run.py) (як
запустити так само — [наприкінці](#reproduce)).

## Шлях одного запиту { #path }

Уяви посилку, що їде з сортувального центру до адресата. На кожному пункті її сканують, зважують, ставлять
штамп — і лише в кінці відкривають. Дорогою назад — так само, у зворотному порядку: кожен пункт ставить свою
позначку на квитанції.

Запит `PATCH /api/news/1` проходить **усе**: nginx, middleware, перевірку токена, сесію бази, SQL, перевірку
відповіді, COMMIT, інвалідацію кешу.

```mermaid
sequenceDiagram
    participant C as клієнт
    participant N as nginx
    participant RC as request_context
    participant SH as SecurityHeaders
    participant RL as rate_limit
    participant IC as invalidate_cache
    participant D as Depends
    participant E as update_news
    participant DB as база
    participant R as Redis
    C->>N: PATCH /api/news/1 + Bearer
    N->>RC: X-Forwarded-For = адреса клієнта
    RC->>SH: request_id, старт таймера
    SH->>RL: загортає send — і все
    RL->>IC: PATCH — не «дорога» дія, без ліміту
    IC->>D: call_next
    D->>D: require_admin — JWT чинний
    D->>DB: get_db — сесія, SELECT news WHERE id = 1
    D->>E: body: NewsPatch, row: NewsRow
    E-->>D: row (category змінено в пам'яті)
    D->>D: NewsOut з row — відповідь готова
    D->>DB: get_db після yield — UPDATE + COMMIT
    D-->>IC: 200
    IC->>R: INCR news:version
    IC-->>SH: 200
    SH-->>RC: + nosniff, DENY, CSP …
    RC-->>N: X-Request-ID, X-Process-Time, рядок журналу
    N-->>C: 200 JSON
```

Справжній журнал цього запиту (у локальному запуску без nginx; SQL видно, бо в журналі увімкнено
`sqlalchemy.engine.Engine`; довгий перелік стовпців скорочено до `…`):

```text
12:35:39 INFO sqlalchemy.engine.Engine: BEGIN (implicit)
12:35:39 INFO sqlalchemy.engine.Engine: SELECT news.id, news.url, news.title, … news.lead, news.brief
FROM news
WHERE news.id = ?
12:35:39 INFO sqlalchemy.engine.Engine: [generated in 0.00018s] (1,)
12:35:39 INFO sqlalchemy.engine.Engine: UPDATE news SET category=? WHERE news.id = ?
12:35:39 INFO sqlalchemy.engine.Engine: [generated in 0.00016s] ('Політика', 1)
12:35:39 INFO sqlalchemy.engine.Engine: COMMIT
12:35:39 INFO news_hub: t06 PATCH /api/news/1 → 200 15.2 ms
```

Заголовки відповіді (усі, які додав застосунок; `date`, `server`, `content-length`, `content-type` — від uvicorn):

```text
HTTP/1.1 200 OK
x-content-type-options: nosniff
x-frame-options: DENY
referrer-policy: no-referrer
cross-origin-opener-policy: same-origin
content-security-policy: default-src 'none'; frame-ancestors 'none'
x-request-id: t06
x-process-time: 15.2ms
```

`X-Request-ID: t06` передав клієнт — і саме його видно в журналі й у відповіді. Без заголовка
`request_context` генерує 8 символів з `uuid4` (у цьому запуску — `13925460`). П'ять заголовків безпеки
дописав `SecurityHeadersMiddleware` — вони є на **кожній** відповіді запуску, зокрема на `404`, `422` і `429`.

??? question "Подумай: навіщо клієнту передавати власний `X-Request-ID`, якщо сервер і так його згенерує?"
    Щоб один id пройшов крізь **кілька** систем. Фронтенд адмінки генерує id, записує його у свій журнал і
    надсилає в заголовку. Коли Дмитро помітить, що збереження не спрацювало о 12:35, він знайде id у
    журналі фронтенду, а потім — той самий id у журналі API (`docker compose logs api | grep t06`). Без спільного
    id довелося б зіставляти записи за часом, а за одну секунду їх можуть бути сотні.

## Крок за кроком { #trace }

Той самий запит — з даними на кожному кроці:

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph S1["1 · nginx"]
        direction LR
        A1["X-Forwarded-For<br>= $remote_addr"] --> A2["proxy_pass<br>api:8000"]
    end
    subgraph S2["2 · uvicorn"]
        direction LR
        B1["XFF від nginx<br>(типово 172.28.0.10)?"] -->|"так"| B2["request.client.host<br>= адреса клієнта"]
    end
    subgraph S3["3 · request_context"]
        direction LR
        C1["X-Request-ID: t06"] --> C2["perf_counter()<br>старт"]
    end
    subgraph S4["4 · rate_limit"]
        direction LR
        D1["limited_action<br>PATCH → None"] --> D2["без лічильника<br>далі"]
    end
    subgraph S5["5 · Depends"]
        direction LR
        E1["require_admin<br>role = admin"] --> E2["get_news_or_404<br>SELECT … id = 1"]
    end
    subgraph S6["6 · ендпоінт і відповідь"]
        direction LR
        F1["setattr(row,<br>category, Політика)"] --> F2["NewsOut<br>from_attributes"]
    end
    subgraph S7["7 · get_db після yield"]
        direction LR
        G1["UPDATE news<br>SET category"] --> G2["COMMIT"]
    end
    subgraph S8["8 · invalidate_cache"]
        direction LR
        H1["PATCH, 200,<br>/api/news…"] --> H2["INCR news:version<br>1 → 2"]
    end
    subgraph S9["9 · SecurityHeaders"]
        direction LR
        J1["http.response.start"] --> J2["+ nosniff, DENY,<br>CSP, …"]
    end
    subgraph S10["10 · request_context"]
        direction LR
        I1["X-Process-Time<br>15.2ms"] --> I2["t06 PATCH /api/news/1<br>→ 200 15.2 ms"]
    end
    S1 --> S2 --> S3 --> S4 --> S5 --> S6 --> S7 --> S8 --> S9 --> S10

    class A1,A2,B2,C1,C2,D2,E2,F1,F2,G1,J1 step
    class B1,D1,E1,H1 decision
    class G2,H2,J2,I1,I2 success
```

| Крок | Код | Що відбувається | Якщо не так |
|---|---|---|---|
| 1 · nginx | `nginx/nginx.conf`, `location /` | `X-Forwarded-For` **перезаписується** `$remote_addr`, а не дописується | клієнт сам надіслав би `X-Forwarded-For: будь-що` і обійшов ліміт входу ([крок 11](../tutorials/11_compose_deploy/nginx_real_ip.md)) |
| 2 · uvicorn | `FORWARDED_ALLOW_IPS: ${NGINX_IP:-172.28.0.10}` у `docker-compose.yml` | заголовку вірять лише від nginx; `request.client.host` — адреса клієнта | без nginx (локально) — адреса з'єднання: у запуску нижче ключі `rate:*:127.0.0.1` |
| 3 · `request_context` | `middleware.py:78` | найзовнішній middleware: бачить увесь час, зокрема інших middleware | — |
| — · `SecurityHeadersMiddleware` | `middleware.py:108` | до ендпоінта нічого не робить: лише загортає `send` | — |
| 4 · `rate_limit` | `middleware.py:196`, `limited_action` — `middleware.py:159` | лише `POST`: вхід, збір, дії з моделлю; решта — без лічильника | понад ліміт → `429` **без** виклику ендпоінта ([нижче](#rate-limit)); Redis недоступний → запит іде далі без ліміту з `WARNING`, вхід — `503` |
| — · `invalidate_cache` | `middleware.py:232` | до ендпоінта нічого не робить, лише `call_next` | — |
| 5 · `Depends` | `api.py:976` — `dependencies=[AdminDep]`, `RowDep` | залежності маршруту (`AdminDep`) — **першими**, потім параметри ендпоінта; `get_news_or_404` → `get_repo` → `get_db` відкриває сесію | немає токена → `401` ще до сесії бази; немає новини → `404` і `ROLLBACK` |
| 6 · ендпоінт | `api.py:979` `update_news` | `model_dump(exclude_unset=True)` — лише передані поля; `refresh_search_text(row)` — новий рядок пошуку; FastAPI одразу будує `NewsOut` з об'єкта | `{"category": null}` → `422` від валідатора `not_null` (`api.py:492`) |
| 7 · COMMIT | `db.py:49` `get_db`, `api.py:329` `scope="function"` | вихід з `get_db` — **до** відправлення відповіді; `autoflush=False`, тож `UPDATE` іде саме тут, разом з COMMIT | COMMIT не вдався → `500`, а не `200` (`test_crud.py::test_failed_commit_is_500_not_200`) |
| 8 · `invalidate_cache` | `middleware.py:232` | метод запису, статус < 400, шлях `/api/news…`, `/api/scrape` чи `/api/sources/…/fetch` → нова версія кешу | `409`, `422`, `401` версію не чіпають — кеш лишається чинним; Redis недоступний → `WARNING`, відповідь та сама (`201`/`200`) |
| 9 · заголовки безпеки | `middleware.py:126` `send_with_headers` | у повідомленні `http.response.start` дописує `SECURITY_HEADERS` (`middleware.py:67`) і, крім `/docs` і `/redoc`, `Content-Security-Policy`; на `/app` (Mini App у фреймі Telegram) — без `X-Frame-Options` | `setdefault`: заголовок, який поставив ендпоінт, не перезаписується |
| 10 · журнал | `middleware.py:78` | один рядок на запит: id, метод, шлях, статус, мс | необроблений виняток → рядок `ERROR … → 500 <назва винятку>`, а відповідь `500` з тим самим `X-Request-ID` будує `internal_error` (`api.py:320`) |

??? question "Подумай: ендпоінт уже повернув `row`, FastAPI вже збудував з нього JSON. Що, як `COMMIT` на кроці 7 впаде — наприклад, база саме перезапускається?"
    Клієнт отримає `500`, а не `200`. Ось чому `SessionDep` оголошено з `scope="function"` (`api.py:329`): з ним
    FastAPI виходить з `get_db` — і виконує `COMMIT` — **до** того, як надіслати відповідь. Без нього (типовий
    `scope="request"` з FastAPI 0.118) код після `yield` ішов би вже після відповіді: клієнт побачив би `200`,
    Дмитро — «збережено», а в базі — стара категорія. Тест `test_crud.py::test_failed_commit_is_500_not_200`
    стоїть саме на цій межі ([крок 3, `scope`](../tutorials/03_sqlalchemy_alembic/session_per_request.md#scope)).

### Порядок middleware { #middleware-order }

`api.py:316–319` реєструє middleware знизу вгору: **останній зареєстрований — зовнішній**.

```python title="news_hub/api.py (фрагмент)"
app.middleware("http")(invalidate_cache)
app.middleware("http")(rate_limit)
app.add_middleware(SecurityHeadersMiddleware)
app.middleware("http")(request_context)
```

Уяви матрьошку: першою ти ставиш на стіл найменшу, а потім надягаєш на неї щоразу більшу. Остання — зовнішня,
і саме її торкається рука першою. `app.middleware("http")` і `app.add_middleware` додають шари в одну матрьошку,
тож правило «останній — зовнішній» діє для обох. Запит іде
`request_context → SecurityHeadersMiddleware → rate_limit → invalidate_cache → ендпоінт`, відповідь — навпаки.

??? question "Подумай: що зламається, якщо поміняти місцями `rate_limit` і `invalidate_cache`?"
    Тоді `invalidate_cache` стане **зовнішнім** щодо `rate_limit`. Відповідь `429` від ліміту пройде через нього —
    але `429 ≥ 400`, тож кеш не скинеться. Тут нічого не зламається.

    Зламається інше: правило «middleware, що відповідає сам, має стояти раніше за тих, хто реагує на відповідь
    ендпоінта» перестане бути видимим з коду. Справжні поломки — в інших перестановках:

    - `request_context` всередині — `429` не потрапить у журнал (його поверне зовнішній `rate_limit`, а
      `request_context` до цього запиту не дійде);
    - `SecurityHeadersMiddleware` всередині `rate_limit` — `429` прийде **без** заголовків безпеки.

    У запуску `t18` — `429` з рядком журналу `t18 POST /api/scrape → 429 0.7 ms` і з `nosniff`: обидва шари
    стоять зовні, де треба. Що буде, якщо переплутати, — [крок 4](../tutorials/04_middleware_redis/middleware.md#wrong-order).

Чому порядок саме такий:

- `request_context` зовні — у журнал потрапляє і `429` від `rate_limit`;
- `SecurityHeadersMiddleware` зовні від `rate_limit` — заголовки безпеки отримує і `429`, якого ендпоінт не бачив;
- `rate_limit` перед `invalidate_cache` — відхилений запит не дійде до ендпоінта і не скине кеш;
- `invalidate_cache` найближче до ендпоінта — він отримує відповідь, коли COMMIT уже відбувся.

### Чому заголовки безпеки — чистий ASGI { #pure-asgi }

Три інших шари — функції з `call_next`: Starlette загортає кожну в `BaseHTTPMiddleware`. Такий шар запускає
внутрішній застосунок в окремій задачі й передає відповідь назовні потоком, тож кожен ще один такий шар
змінює, **коли** закінчуються фонові задачі відносно моменту, коли клієнт отримав відповідь.

Заголовки безпеки спершу були четвертою такою функцією — і в кроці 8 тести фонового аналізу
(`POST /api/analyze/jobs`, потім `GET` статусу) почали іноді падати з `KeyError: 'job_id'`. Виміри під час
виправлення — інтеграційні тести кроку 8 (`pytest -m integration`), два заходи по 5–15 прогонів:

| Варіант | Падінь `pytest -m integration` (крок 8) |
|---|---|
| без шару заголовків | 0 з 8 |
| заголовки — ще один `@app.middleware("http")` | 3 з 20 (2 з 5, потім 1 з 15) |
| заголовки — чистий ASGI (`SecurityHeadersMiddleware`) | 0 з 25 (0 з 10, потім 0 з 15) |

Це гонка, і вона залежить від швидкості машини: повторний вимір того самого варіанта з
`@app.middleware("http")` на іншій машині дав 0 падінь з 6 повних запусків. Тобто «зелено в мене» не доводить,
що гонки немає, — і саме тому виправлення не в тестах, а в шарі.

`SecurityHeadersMiddleware` (`middleware.py:108`) не потребує ні тіла запиту, ні тіла відповіді: він підміняє
`send` і в першому повідомленні `http.response.start` дописує заголовки. Окремої задачі, потоку й копії
відповіді немає — порядок «відповідь → фонові задачі» лишається таким, яким його дають три інші шари. І
WebSocket він пропускає без змін (`scope["type"] != "http"`).

Правило: middleware, якому досить заголовків, — чистий ASGI; `@app.middleware("http")` — коли потрібні
`Request` і `Response` цілком (як `rate_limit`, що повертає власний `429`).

### Порядок залежностей { #dependency-order }

Для `PATCH /api/news/{news_id}` FastAPI будує дерево залежностей і вирішує його згори донизу:

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    EP["update_news<br>body: NewsPatch, row: RowDep"]
    EP --> AD["AdminDep<br>require_admin"]
    AD --> GS["get_admin_settings<br>app.state.admin"]
    AD --> BS["bearer_scheme<br>Authorization"]
    EP --> RW["RowDep<br>get_news_or_404"]
    RW --> RP["RepoDep<br>get_repo"]
    RP --> SD["SessionDep<br>get_db, scope=function"]
    EP --> BD["NewsPatch<br>тіло JSON"]
    GS -->|"None"| E503["503"]
    BS -->|"немає, підробка, строк"| E401["401"]
    AD -->|"role не admin"| E403["403"]
    RW -->|"None"| E404["404"]
    BD -->|"null, довжина"| E422["422"]

    class EP,RW,RP,BD,BS,GS step
    class AD decision
    class SD success
    class E503,E401,E403,E404,E422 error
```

Залежність, яка трапляється в дереві кілька разів (наприклад, `SessionDep` у `get_repo` і `get_sources`),
виконується **один раз** на запит — тому в ендпоінті й у `get_news_or_404` той самий `AsyncSession`, і все
йде в одній транзакції. Тестам цього досить, щоб підмінити весь ланцюжок одним рядком:
`app.dependency_overrides[get_db] = …` ([Що перевіряють тести](test_map.md#fixtures)).

## Інші запити того самого запуску { #run }

`PATCH` — лише один з двадцяти восьми запитів запуску. Кожен з них іде своєю гілкою, і разом вони показують
майже всі шляхи, які варто знати. Колонка «SQL» — що з'явилось у журналі SQLAlchemy:

| id | Запит | Статус | SQL | Що сталося |
|---|---|---|---|---|
| `t00` | `GET /health/ready` | 200 | `SELECT 1`, `COMMIT` | `{"status":"ok","checks":{"database":"ok","redis":"ok"}}` |
| `t01` | `GET /api/news?limit=2` | 200 | `SELECT … LIMIT ? OFFSET ?` | база порожня; `X-Cache: MISS` |
| `t02` | `POST /api/admin/token` | 200 | — | 174.3 ms — це bcrypt, 12 раундів; він іде в пулі потоків (`run_in_threadpool`, `api.py:1159`), тож цикл подій тим часом обслуговує інші запити; `Cache-Control: no-store` |
| `t03` | `POST /api/scrape` (`snapshot`) | 200 | один `INSERT … VALUES (…) × 168 … ON CONFLICT (url) DO NOTHING RETURNING id, title, url, lang, source, lead, brief`, `SELECT count(*)` | `news_saved: 168`; `X-RateLimit-Remaining: 4`; **після** відповіді — розбір по подіях і WebSocket ([нижче](#background)) |
| `t04` | `GET /api/news?limit=2` | 200 | `SELECT …` | `X-Cache: MISS`, 3.0 ms |
| `t05` | те саме | 200 | **немає** | `X-Cache: HIT`, 1.2 ms — база не потрібна |
| `t06` | `PATCH /api/news/1` | 200 | `SELECT`, `UPDATE`, `COMMIT` | [шлях вище](#path) |
| `t07` | `GET /api/news?limit=2` | 200 | `SELECT …` | `MISS`: версія кешу змінилась, `"category":"Політика"` |
| `t08` | `GET /api/news/99999` | 404 | `SELECT … WHERE news.id = ?`, **`ROLLBACK`** | виняток у залежності → `get_db` відкочує |
| `t09` | `GET /api/news?limit=0` | 422 | **немає** | `"loc":["query","limit"]`, `"ctx":{"ge":1}` — до бази не дійшло |
| `t10` | `POST /api/news` (той самий url) | 409 | `INSERT …`, **`ROLLBACK`** | унікальність `url` гарантує база, `IntegrityError` → 409 |
| `t11` | `POST /api/news/2/analyze` | 200 | `SELECT`, `UPDATE news SET summary=?, ai_category=?, sentiment=?, keywords=?, analyzed_at=?, search_text=?`, `COMMIT` | `"source":"llm","model":"fake"`; `X-RateLimit-Remaining: 9` |
| `t12` | те саме ще раз | 200 | `SELECT`, `COMMIT` | `"source":"db"` — модель не викликали |
| `t13` | `POST /api/scrape/jobs` | 202 | `INSERT … ON CONFLICT` — **після** рядка журналу запиту | задача — після відповіді |
| `t14` | `GET /api/scrape/jobs/151934bb9b7e` | 200 | — | `"status":"done","news_found":168,"news_saved":0` |
| `t15` | `POST /api/scrape` без токена | 401 | — | `X-RateLimit-Remaining: 2` |
| `t16` | `POST /api/scrape`, `Bearer abc.def.ghi` | 401 | — | `"недійсний токен"`, `X-RateLimit-Remaining: 1` |
| `t17` | `POST /api/scrape` з токеном | 200 | `INSERT … ON CONFLICT`, `SELECT count(*)` | `news_saved: 0` — ті самі 168 новин; `Remaining: 0` |
| `t18` | `POST /api/scrape` | 429 | — | `Retry-After: 59`; ендпоінт не викликався |
| `t19` | `POST /api/webhooks/scrape`, підпис HMAC, `X-Webhook-Delivery: dd0123456789abcd` | 202 | `INSERT …` у фоні | без JWT: свій захист — підпис; `"job_id":"af7208626bb0"` |
| `t20` | той самий запит удруге, байт у байт | 200 | — | `"job_id":"af7208626bb0"`, `"status":"running"` — те саме завдання, другого збору немає |
| `t21` | та сама доставка через 3 с: новий час, **новий** підпис | 200 | — | `"job_id":"af7208626bb0"`, `"status":"done"` — повтор впізнано за id доставки, а не за підписом |
| `t22` | `POST /api/admin/token`, неправильний пароль, двічі | 401, 401 | — | 172.1 і 172.4 ms — bcrypt іде й на невдалий вхід; лічильник `login:fail:…` = 2 |
| `t23` | `GET /api/features` | 200 | — | `"analysis":false` — `FakeLLM` не модель, людям чесно кажуть, що аналізу немає |
| `t24` | `GET /api/events/top?limit=2` | 200 | `SELECT coalesce(news.event_id, news.id) …`, `SELECT … WHERE coalesce(…) IN (…)` | подій з 2+ джерел немає (усі 168 новин — з одного сайту), тож `"events":[]`, а поодинокі — у `"more"` |
| `t25` | `GET /api/subscriptions/1001` з токеном **адміна** | 403 | — | `"лише для Telegram-бота"` — службовий ендпоінт бота |
| `t26`–`t27` | `POST`, `GET /api/subscriptions/1001` через `NewsHubClient` | 201, 200 | `INSERT … ON CONFLICT (chat_id, keyword) DO NOTHING RETURNING id` | бот — клієнт API ([Архітектура проєкту](architecture.md#bot-client)) |

Журнал `t11`–`t25` без SQL-рядків:

```text
12:35:39 INFO news_hub: t11 POST /api/news/2/analyze → 200 24.7 ms
12:35:39 INFO news_hub: t12 POST /api/news/2/analyze → 200 3.4 ms
12:35:39 INFO news_hub: t13 POST /api/scrape/jobs → 202 4.8 ms
12:35:40 INFO news_hub: t14 GET /api/scrape/jobs/151934bb9b7e → 200 3.8 ms
12:35:40 INFO news_hub: t15 POST /api/scrape → 401 1.1 ms
12:35:40 INFO news_hub: t16 POST /api/scrape → 401 1.0 ms
12:35:40 INFO news_hub: t17 POST /api/scrape → 200 26.8 ms
12:35:40 WARNING news_hub: rate limit scrape: 127.0.0.1 count=6
12:35:40 INFO news_hub: t18 POST /api/scrape → 429 0.7 ms
12:35:40 INFO news_hub: t19 POST /api/webhooks/scrape → 202 4.5 ms
12:35:40 INFO news_hub: t20 POST /api/webhooks/scrape → 200 3.8 ms
12:35:43 INFO news_hub: t21 POST /api/webhooks/scrape → 200 2.1 ms
12:35:43 INFO news_hub: t22-1 POST /api/admin/token → 401 172.1 ms
12:35:44 INFO news_hub: t22-2 POST /api/admin/token → 401 172.4 ms
12:35:44 INFO news_hub: t23 GET /api/features → 200 2.5 ms
12:35:44 INFO news_hub: t24 GET /api/events/top → 200 9.1 ms
12:35:44 INFO news_hub: t25 GET /api/subscriptions/1001 → 403 3.1 ms
```

??? question "Подумай: `t09` (`limit=0`) відповів за 0.8 ms, `t15` (без токена) — за 1.1 ms, а `t02` (вхід) — за 174 ms. Що це каже про те, **де** на шляху запиту народжується кожна відповідь?"
    Чим раніше на шляху відповідь — тим вона дешевша. `422` народжується ще під час розбору параметрів: ні
    сесії, ні SQL. `401` — у залежності `require_admin`, до сесії бази. А вхід виконує bcrypt — навмисно повільну
    функцію, щоб перебір паролів коштував дорого. Тому статус-коди — це ще й карта витрат: [нижче](#status-codes)
    видно, на якому етапі народжується кожен.

### Повтор webhook: те саме завдання { #webhook-replay }

`t19`–`t21` — захист від повтору, як він працює у фінальній версії (`api.py:1393` `scrape_webhook`):

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph W1["1 · verify_signature"]
        direction LR
        A1["час, id доставки,<br>HMAC(час.id.тіло)"] --> A2{"усе<br>збігається?"}
    end
    subgraph W2["2 · claim_delivery"]
        direction LR
        B1["SET webhook:delivery:id<br>job_id NX EX 600"] --> B2{"ключ<br>новий?"}
    end
    subgraph W3["3 · нова доставка t19"]
        direction LR
        C1["JobStore.create<br>з тим самим job_id"] --> C2["202<br>збір у фоні"]
    end
    subgraph W4["4 · повтор t20, t21"]
        direction LR
        D1["GET ключа<br>→ af7208626bb0"] --> D2{"завдання<br>уже є?"}
    end
    A2 -->|"ні"| R401["401"]
    A2 -->|"так"| W2
    B2 -->|"так"| W3
    B2 -->|"ні"| W4
    D2 -->|"так"| R200["200<br>те саме завдання"]
    D2 -->|"ні"| R409["409<br>ще обробляється"]

    class A1,B1,C1,D1 step
    class A2,B2,D2 decision
    class C2,R200 success
    class R401,R409 error
```

??? question "Подумай: чому ключ повтору — id доставки, а не сам підпис? Підпис же теж унікальний для кожного запиту."
    Саме тому, що він **занадто** унікальний. Відправник, що не дочекався відповіді, повторює доставку з новим
    часом (`t21`) — отже, з новим підписом. Якби ключем був підпис, повтор виглядав би як нова подія, і збір
    запустився б удруге. Так і було раніше.

    id доставки (`X-Webhook-Delivery`, як `X-GitHub-Delivery`) відправник не змінює між повторами, а сам id входить
    у підпис (`webhooks.py:57` `sign`: `"<час>.<id>." + тіло`) — тож підробити його без секрету не можна.

Ще одне рішення — `200` замість `409` для повтору: відправник, що не дочекався першої відповіді, бачить успіх і
не повторює по колу. `409` лишився для рідкої гонки — друга доставка прийшла, поки перша ще не створила
завдання (`test_webhooks_api.py::test_resent_delivery_with_new_signature_does_not_scrape_twice`,
`test_webhooks.py::test_same_delivery_is_claimed_once`).

### Кеш: MISS, HIT, нова версія { #cache }

`list_news` (`api.py:691`) — cache-aside: спершу ключ, потім Redis, і лише на промаху — база.

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph K1["1 · ключ"]
        direction LR
        A1["GET news:version<br>→ 1"] --> A2["sha1(параметри)[:12]<br>025d3dc46bc9"]
    end
    subgraph K2["2 · Redis"]
        direction LR
        B1["GET news:v1:list:025d3dc46bc9"] --> B2{"є?"}
    end
    subgraph K3["3 · промах t04"]
        direction LR
        C1["repo.find<br>SELECT … LIMIT 2"] --> C2["SET … EX 60<br>X-Cache: MISS"]
    end
    subgraph K4["4 · влучання t05"]
        direction LR
        D1["готовий JSON<br>без SQL"] --> D2["X-Cache: HIT<br>1.2 ms"]
    end
    K1 --> K2
    B2 -->|"ні"| K3
    B2 -->|"так"| K4

    class A1,A2,B1,C1 step
    class B2 decision
    class C2,D1,D2 success
```

Після `t06` версія стала `2`, і `t07` шукав уже `news:v2:list:025d3dc46bc9` — тому `MISS`. Старі ключі ніхто не
видаляє: їх прибере TTL. Після всіх запитів у Redis лежали `news:v0:…`, `news:v1:…`, `news:v2:…` з тим самим
хешем параметрів, а `news:version` дорівнював `7` — що саме його збільшило, розібрано в
[Модель даних → Redis](data_model.md#cache-version).

### Rate limit рахує й невдалі спроби { #rate-limit }

`rate_limit` стоїть **перед** перевіркою токена: лічильник `rate:scrape:<клієнт>` росте на кожен
`POST /api/scrape*` — і з токеном, і без. У запуску: `t03` (200) → 4, `t13` (202) → 3, `t15` (401) → 2,
`t16` (401) → 1, `t17` (200) → 0, `t18` → `429`.

??? question "Подумай: `t15` і `t16` — анонім без чинного токена. Чому їхні спроби взагалі рахуються? Хіба не чесніше рахувати лише справжні збори?"
    Ліміт захищає дві речі: дорогу дію (завантаження чужого сайту) і **перебір**. Якби невдалі спроби не
    рахувалися, перебір токенів був би безкоштовним: хоч мільйон спроб за хвилину. А так кожна спроба
    витрачає ліміт, і після п'ятої — `429` без жодної перевірки підпису.

    Ціна — анонім з тієї самої адреси може витратити ліміт адміна. За nginx адреса — справжня адреса клієнта, тож
    «та сама адреса» — це справді той самий клієнт. Чому вікно фіксоване і де його межа —
    [крок 4](../tutorials/04_middleware_redis/rate_limit.md#fixed-window).

Що таке «клієнт» у ключі, вирішує `rate_client` (`middleware.py:177`). Зазвичай — адреса. Але бот — клієнт API, і
всі його користувачі приходять з однієї адреси; ділити один ліміт на всіх було б несправедливо. Тому з
перевіреним токеном ролі `bot` ключ — `tg<X-Bot-User>`, а з токеном людини з Mini App — її `sub`. Без чинного
токена заголовок `X-Bot-User` ігнорується: інакше будь-хто обходив би ліміт, вигадуючи id.

| Дія (`limited_action`) | Які запити | Ліміт (`LIMITS`, `middleware.py:61`) |
|---|---|---|
| `login` | `POST /api/admin/token` | 5 за 300 с |
| `scrape` | `POST /api/scrape*`; збирач за розкладом — той самий ліміт, ключ `collector` | 5 за 60 с |
| `analyze` | `POST …/analyze`, `…/explain`, `…/analysis`, `/api/analyze*`, `/api/ask`, `/api/analytics/summary` | 10 за 60 с |
| `web` | пошук у мережі з `GET /api/search` — рахує сам ендпоінт і лише коли справді йде в мережу | 10 за 60 с |

Вхід адміна має **два** лічильники. `rate_limit` рахує спроби з однієї адреси (`rate:login:<адреса>`) — атаку з
тисячі адрес він не помічає. Тому в ендпоінті є ще `LoginGuard` (`security.py:133`, виклик — `api.py:1154`): він
рахує лише **невдалі** входи на одне ім'я з усіх адрес разом (`login:fail:<sha256 імені>`, 20 за 900 с). Понад
ліміт — `429` з `Retry-After`, і bcrypt навіть не запускається; успішний вхід лічильник видаляє
([Патерни в коді](patterns.md#login-guard)).

### Фонові задачі — після відповіді { #background }

У `t13` рядок журналу запиту (`→ 202 4.8 ms`) стоїть **перед** `INSERT` фонової задачі:

```text
12:35:39 INFO news_hub: t13 POST /api/scrape/jobs → 202 4.8 ms
INFO:     127.0.0.1:55536 - "POST /api/scrape/jobs HTTP/1.1" 202 Accepted
12:35:39 INFO sqlalchemy.engine.Engine: BEGIN (implicit)
12:35:39 INFO sqlalchemy.engine.Engine: INSERT INTO news (url, title, source, lang, category, published_time, original_title, search_text, lead, brief) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?), …
12:35:39 INFO sqlalchemy.engine.Engine: COMMIT
```

`BackgroundTasks` виконуються, коли відповідь уже відправлена. Тому `run_scrape_job` відкриває **власну** сесію
(`jobs.py:85`): сесія запиту на цей момент закрита.

`t03` — синхронний збір, але й у нього є «хвіст» після відповіді. Ендпоінт додає фоновою задачею `NewsFanout`
(`api.py:820`) — і вже після рядка `t03 … → 200` у журналі йдуть 168 рядків
`UPDATE news SET event_id=? WHERE news.id = ?` (розбір по подіях), а потім клієнт WebSocket, підключений заздалегідь,
отримує повідомлення:

```text
ws     /ws/news — type=news items=168 first={"id": 1, "title": "Реформа ЗСУ", "url": "https://www.rbc.ua/rus/news/reforma-zsu-kih-zmin-armiyi-chekati-vzhe-177764421
```

??? question "Подумай: чому розсилка й публікація в WebSocket ідуть фоновою задачею **після** відповіді, а не просто в кінці ендпоінта, перед `return`?"
    Дві причини.

    1. **COMMIT.** У кінці ендпоінта транзакція ще не закомічена (`get_db` комітить після ендпоінта). Розсилка,
       що прочитала б нові новини іншою сесією, могла б їх не побачити, — а WebSocket повідомив би клієнтів про
       новини, яких ще немає в базі. Фонова задача запускається після відповіді, тобто гарантовано після COMMIT.
    2. **Час.** Розбір 168 новин по подіях — 168 `UPDATE`. Адмін, що натиснув «зібрати», не має на це чекати.

    Ціна — збій у фоні ніхто не побачить у відповіді. Тому кожен крок `NewsFanout` загорнуто в `try/except` з
    `logger.exception`: збій Redis не зупиняє розсилку підписникам, а збій моделі в темах — публікацію в WebSocket.

Коли саме фонові задачі закінчуються відносно відповіді, залежить і від шарів middleware — [вище](#pure-asgi).

## Звідки береться кожен код відповіді { #status-codes }

Статус народжується на певному етапі шляху — і що раніше етап, то менше роботи виконано:

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    B{"тіло<br>> 1 МіБ?"} -->|"так"| R413["413"]
    B -->|"ні"| M{"rate_limit:<br>ліміт вичерпано?"}
    M -->|"так"| R429["429<br>Retry-After"]
    M -->|"ні"| RT{"маршрут<br>є?"}
    RT -->|"ні"| R404a["404 / 405"]
    RT -->|"так"| DP{"залежності<br>і валідація"}
    DP -->|"не налаштовано"| R503a["503"]
    DP -->|"токен"| R401["401 / 403"]
    DP -->|"об'єкта немає"| R404["404"]
    DP -->|"query, body"| R422["422"]
    DP -->|"ок"| EN{"ендпоінт"}
    EN -->|"url уже є"| R409["409"]
    EN -->|"забагато невдач<br>під іменем"| R429b["429<br>Retry-After"]
    EN -->|"адреса заборонена"| R400["400"]
    EN -->|"LLMError"| H{"llm_error_handler"}
    H -->|"CircuitOpen"| R503b["503<br>Retry-After"]
    H -->|"інша"| R502["502"]
    EN -->|"ок"| CM{"COMMIT"}
    CM -->|"помилка"| R500["500"]
    CM -->|"ок"| R200["200 / 201 / 202 / 204"]

    class B,M,RT,DP,EN,H,CM decision
    class R413,R429,R429b,R404a,R503a,R401,R404,R422,R409,R400,R503b,R502,R500 error
    class R200 success
```

| Статус | Де народжується | Приклад |
|---|---|---|
| `400` | `api.py:1212` `unsafe()` — `UnsafeURL` з `safe_fetch`; `api.py:1463` — тіло не update Telegram | `POST /api/sources` з `http://169.254.169.254/` |
| `401` | `security.py:235` `_payload` — немає токена, прострочений, недійсний; `api.py:1161` — неправильний пароль; `WebhookRejected` (`webhooks.py:39`); `api.py:1459` — секрет Telegram; `api.py:2286` — підроблений `initData` Mini App | `t15`, `t16`, `t22` |
| `403` | `security.py:247` / `:256` / `:265` — підпис правильний, але роль не та | `t25`; `test_admin_api.py::test_valid_token_without_admin_role_is_403` |
| `404` | `api.py:442` новина, `:875` задача збору, `:1102` задача аналізу, `:1219` джерело, `:1742` підписка, `:1822` тема, `:2002` подія | `t08` |
| `409` | `api.py:942` — url новини вже є; `:1261` — джерело вже є; `:1413` — та сама доставка webhook ще обробляється; `:1728`, `:1807` — забагато підписок чи тем | `t10` |
| `413` | FastAPI: `max_body_size=MAX_BODY_SIZE` (1 МіБ, `api.py:238`) — ще до розбору JSON і перевірки токена | `test_api.py` |
| `422` | FastAPI — query, path, body; `api.py:937` — `NewsItem` не прийняв новину з `POST /api/news`; `api.py:492` — `null` у `PATCH`; `:1406` — тіло webhook; `:1721`, `:1810` — слово чи тема | `t09` |
| `429` | `middleware.py:196` — до ендпоінта; `api.py:1157` — `LoginGuard`: забагато невдалих входів під іменем | `t18` |
| `500` | невдалий COMMIT (виняток з `get_db`) і будь-який неперехоплений виняток; тіло — `{"detail": "Internal Server Error"}` з `X-Request-ID` (`internal_error`, `middleware.py:96`) | `test_crud.py::test_failed_commit_is_500_not_200`; `test_redis.py::test_unhandled_error_is_500_with_request_id` |
| `502` | `api.py:435` — провайдер LLM не відповів (`LLMUnavailable`) або двічі невалідна відповідь (`InvalidLLMOutput`); `api.py:1333`, `:1337` — RSS-джерело недоступне чи не RSS | `test_analyze_api.py::test_provider_down_502` |
| `503` | `security.py:217` — адмінку не налаштовано; `middleware.py:196` — вхід, коли Redis недоступний (з `Retry-After`); `api.py:414` — немає ключа LLM; `api.py:432` — breaker відкритий (з `Retry-After`); `api.py:1354` — немає `WEBHOOK_SECRET`; `api.py:1457` — бот вимкнений; `api.py:2281` — Mini App без бота; `api.py:649` — `/health/ready` | [запуск без адмінки](README.md#run) |

Дві речі в цій таблиці — свідомі рішення, а не випадковість:

- **«LLM не налаштовано» — `503`, а збій провайдера — `502`.** `503` — «ми не можемо зараз» (і `Retry-After`,
  коли breaker відкритий), `502` — «нам погано відповів той, до кого ми ходили». Різні статуси — різні дії
  клієнта: чекати чи повідомляти ([крок 7](../tutorials/07_llm_api/circuit_breaker.md)). Дії «для людей»
  («поясни простіше», «запитай», дайджест) без моделі відповідають не `503`, а `200` з `"analysis": false` і
  поясненням — боту є що показати людині.
- **Неправильне ім'я і неправильний пароль — одна відповідь `401`** з тим самим текстом
  (`test_admin_api.py::test_bad_login_is_one_answer`): відповідь не підказує, що саме вгадано.

Як статуси обирати взагалі — [Коди стану](../01_http_and_rest/status_codes.md).

## Аналіз LLM: що відбувається всередині `t11` { #analyze }

`POST /api/news/2/analyze` — найдовший шлях у застосунку: ендпоінт → обгортка з breaker → кеш → модель →
перевірка відповіді → база.

```mermaid
sequenceDiagram
    participant E as analyze
    participant G as GuardedLLM
    participant B as CircuitBreaker
    participant AC as AnalysisCache
    participant L as FakeLLM
    participant R as Redis
    participant DB as база
    E->>DB: get_news_or_404 — SELECT id = 2
    E->>E: analyzed_at is None — аналізуємо
    E->>AC: get(title)
    AC->>R: GET llm:analysis:b5bf0e76fdebde35
    R-->>AC: немає
    E->>G: generate(prompt, schema=NewsAnalysis)
    G->>B: retry_after()
    B->>R: TTL cb:llm:open → немає
    G->>L: generate
    L-->>G: JSON, 26+49 токенів
    G->>B: record_success() — DEL cb:llm:failures
    E->>E: NewsAnalysis.model_validate_json
    E->>AC: set — EX 604800
    E->>DB: save_analysis — UPDATE (flush)
    E-->>E: AnalyzeOut source=llm
```

Відповідь (скорочено):

```json
{"news_id":2,"source":"llm","model":"fake","input_tokens":26,"output_tokens":49,
 "analyzed_at":"2026-12-16T12:35:39.080684Z",
 "analysis":{"summary":"У Путіна заявили, що вихід на мирну угоду з Україною \"займе багато часу\"",
             "category":"Інше","sentiment":"нейтральна","keywords":["путіна","заявили","вихід","мирну","угоду"]}}
```

Другий виклик (`t12`) до моделі не дійшов: `row.analyzed_at` уже є → `"source":"db"` (`api.py:1045`). Третій
шлях — `"source":"cache"`: новину видалили й зібрали знову, рядок новий, а заголовок той самий — аналіз з Redis за
хешем тексту, без платного виклику (`test_analyze_api.py::test_same_title_after_rescrape_comes_from_cache`).

??? question "Подумай: `FakeLLM` повернув `"category":"Інше"` і переказав заголовок як підсумок. Чому ж `t23` (`/api/features`) каже `"analysis": false`, хоча аналіз щойно «спрацював»?"
    Бо `FakeLLM` — **двійник для тестів**, а не модель. Він повторює заголовок і завжди каже «Інше». Для
    перевірки коду цього досить: схема, кеш, breaker, `UPDATE` — усе справжнє. А людям показувати це як «аналіз»
    нечесно: бот з `FakeLLM` колись писав «Інше: <заголовок>» на кожному рядку дайджесту, і це виглядало як
    аналіз, хоча ним не було.

    Тому для людей є окреме питання — `is_real_llm(llm)` (`llm.py:399`): клієнт є **і** це не `fake`. Адмінський
    `POST …/analyze` працює з будь-яким клієнтом (його й тестують з `FakeLLM`), а `/api/features`, дайджест і
    «поясни простіше» дивляться на `is_real_llm` і чесно кажуть `analysis: false`.

## Як відтворити { #reproduce }

Журнал SQL у застосунку вимкнено (`make_engine(..., echo=False)`). Щоб його побачити, не змінюючи код,
[`trace_run.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/deep_dive/trace_run.py) запускає
uvicorn з Python і вмикає логер SQLAlchemy:

```python title="examples/deep_dive/trace_run.py (запуск сервера)"
RUNNER = """
import logging, sys
import uvicorn
handler = logging.StreamHandler(sys.stdout)
handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s", "%H:%M:%S"))
sql = logging.getLogger("sqlalchemy.engine.Engine")
sql.addHandler(handler); sql.setLevel(logging.INFO); sql.propagate = False
uvicorn.run("news_hub.api:app", host="127.0.0.1", port=PORT)
"""
```

```bash
docker run -d --rm --name trace-redis -p 127.0.0.1:6391:6379 redis:7-alpine
cd steps/12_ci_cd
python ../../examples/deep_dive/trace_run.py        # міграції, сервер, t00…t27, ключі Redis, журнал
docker stop trace-redis
```

Скрипт сам створює тимчасову SQLite-базу, застосовує `alembic upgrade head`, генерує хеш пароля й секрети,
вмикає `LLM_PROVIDER=fake` і `WEB_SEARCH=off` — мережа не потрібна.

Шукати один запит у журналі — за `X-Request-ID`: усі рядки `news_hub` з ним — один запит. На сервері —
`docker compose logs api | grep t06`.

## Довідка { #reference }

| Що | Де |
|---|---|
| порядок middleware | `api.py:316–319`: `request_context` → `SecurityHeadersMiddleware` → `rate_limit` → `invalidate_cache` |
| сесія й COMMIT | `db.py:49` `get_db`; `SessionDep` з `scope="function"` — COMMIT до відповіді |
| ліміти | `LIMITS` (`middleware.py:61`); ключ — `rate:<дія>:<клієнт>`, клієнт — адреса, `tg<id>` (бот) чи `sub` (Mini App) |
| кеш стрічки | `news:v<версія>:list:<sha1[:12]>`, 60 с; запис → `INCR news:version` |
| після відповіді | `BackgroundTasks`: фоновий збір і аналіз, `NewsFanout` (події → WebSocket → підписники), update Telegram |
| статуси | `413` і `429` — до маршрутизації; `401/403/404/422/503` — у залежностях; `409/400/502` — в ендпоінті; `500` — COMMIT |

## Що далі { #next }

[PostgreSQL і Redis разом: що де зберігати, приклад](data_model.md) — що саме лежить у таблицях і ключах, які цей запит читав і писав.

**Офіційна документація:** [Middleware](https://fastapi.tiangolo.com/tutorial/middleware/) — код навколо кожного запиту; [Dependencies](https://fastapi.tiangolo.com/uk/tutorial/dependencies/) — `Depends` і псевдоніми `Annotated`; [Response Model](https://fastapi.tiangolo.com/uk/tutorial/response-model/) — тип відповіді й фільтрація полів.
